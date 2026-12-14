//go:build integration

package contract

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/url"
	"os"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/wait"
)

var databaseURL string

func TestMain(tests *testing.M) {
	os.Exit(runIntegration(tests))
}

func runIntegration(tests *testing.M) (exitCode int) {
	ctx, cancel := context.WithTimeout(context.Background(), 150*time.Second)
	defer cancel()
	var containers []testcontainers.Container
	defer func() {
		if len(containers) == 0 {
			return
		}
		removed := true
		for index := len(containers) - 1; index >= 0; index-- {
			cleanupCtx, cleanupCancel := context.WithTimeout(context.Background(), 20*time.Second)
			if err := containers[index].Terminate(cleanupCtx); err != nil {
				fmt.Fprintln(os.Stderr, "CONTRACT_TEARDOWN_FAILED:", err)
				exitCode = 1
				removed = false
			}
			cleanupCancel()
		}
		if removed {
			fmt.Println("CONTRACT_TEARDOWN_PASS")
		}
	}()
	container, err := testcontainers.GenericContainer(ctx, testcontainers.GenericContainerRequest{
		ContainerRequest: testcontainers.ContainerRequest{
			Image:  "route-postgres:16-alpine",
			Labels: map[string]string{"awf.contract": "true"},
			Env: map[string]string{
				"POSTGRES_USER": "lab", "POSTGRES_PASSWORD": "synthetic-only", "POSTGRES_DB": "lab",
			},
			ExposedPorts: []string{"5432/tcp"},
			WaitingFor: wait.ForLog("database system is ready to accept connections").
				WithOccurrence(2).WithStartupTimeout(90 * time.Second),
		},
		Started: true,
	})
	if container != nil {
		containers = append(containers, container)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "CONTRACT_INFRASTRUCTURE_FAILED:", err)
		return 1
	}
	host, err := container.Host(ctx)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	port, err := container.MappedPort(ctx, "5432/tcp")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	endpoint := url.URL{
		Scheme: "postgres", User: url.UserPassword("lab", "synthetic-only"),
		Host: net.JoinHostPort(host, port.Port()), Path: "/lab", RawQuery: "sslmode=disable",
	}
	databaseURL = endpoint.String()
	if os.Getenv("KAFKA_SERVICE") == "true" {
		broker, err := startKafka(ctx)
		if broker != nil {
			containers = append(containers, broker)
		}
		if err != nil {
			fmt.Fprintln(os.Stderr, "CONTRACT_KAFKA_INFRASTRUCTURE_FAILED:", err)
			return 1
		}
	}
	fmt.Println("CONTRACT_TESTMAIN_READY", endpoint.Host)
	return tests.Run()
}

func TestIntegrationMigrationAndFixture(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	connection, err := pgx.Connect(ctx, databaseURL)
	if err != nil {
		t.Fatal(err)
	}
	defer connection.Close(ctx)
	if _, err := connection.Exec(ctx, "CREATE TABLE records (payload text NOT NULL)"); err != nil {
		t.Fatal(err)
	}
	if os.Getenv("CONTRACT_PLANT_FAILURE") != "1" {
		if _, err := connection.Exec(ctx, "ALTER TABLE records ADD COLUMN verified boolean NOT NULL DEFAULT true"); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := connection.Exec(ctx, "INSERT INTO records (payload) VALUES ($1)", NormalizePayload("  Mixed Case  ")); err != nil {
		t.Fatal(err)
	}
	var payload string
	var verified bool
	if err := connection.QueryRow(ctx, "SELECT payload, verified FROM records").Scan(&payload, &verified); err != nil {
		var postgresError *pgconn.PgError
		if errors.As(err, &postgresError) && postgresError.Code == "42703" {
			fmt.Println("CONTRACT_EXPECTED_SQLSTATE_42703")
		}
		t.Fatal(err)
	}
	if payload != "Mixed Case" || !verified {
		t.Fatalf("unexpected fixture: payload=%q verified=%v", payload, verified)
	}
	fmt.Println("CONTRACT_INTEGRATION_PASS")
}

package agentloop

import (
	"context"
	"fmt"
	"net"
	"net/url"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/wait"
)

func TestPostgresPayload(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	container, err := testcontainers.GenericContainer(ctx, testcontainers.GenericContainerRequest{
		ContainerRequest: testcontainers.ContainerRequest{
			Image:        "route-postgres:16-alpine",
			ExposedPorts: []string{"5432/tcp"},
			Env: map[string]string{
				"POSTGRES_USER": "lab", "POSTGRES_PASSWORD": "synthetic-only", "POSTGRES_DB": "lab",
			},
			WaitingFor: wait.ForLog("database system is ready to accept connections").
				WithOccurrence(2).WithStartupTimeout(90 * time.Second),
		},
		Started: true,
	})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
		defer cancel()
		if err := container.Terminate(ctx); err != nil {
			t.Errorf("terminate PostgreSQL: %v", err)
		}
	})
	host, err := container.Host(ctx)
	if err != nil {
		t.Fatal(err)
	}
	port, err := container.MappedPort(ctx, "5432/tcp")
	if err != nil {
		t.Fatal(err)
	}
	endpoint := &url.URL{
		Scheme: "postgres", User: url.UserPassword("lab", "synthetic-only"),
		Host: net.JoinHostPort(host, port.Port()), Path: "/lab", RawQuery: "sslmode=disable",
	}
	connection, err := pgx.Connect(ctx, endpoint.String())
	if err != nil {
		t.Fatal(err)
	}
	defer connection.Close(ctx)
	t.Logf("PostgreSQL container %s via %s", container.GetContainerID(), endpoint.Host)
	if _, err := connection.Exec(ctx, "CREATE TABLE records (payload text NOT NULL)"); err != nil {
		t.Fatal(err)
	}
	if _, err := connection.Exec(ctx, "INSERT INTO records VALUES ($1)", NormalizePayload("  Mixed Case  ")); err != nil {
		t.Fatal(err)
	}
	var actual string
	if err := connection.QueryRow(ctx, "SELECT payload FROM records").Scan(&actual); err != nil {
		t.Fatal(err)
	}
	if actual != "Mixed Case" {
		t.Fatalf("EXPECTED_PAYLOAD_MISMATCH: got %q; want %q", actual, "Mixed Case")
	}
	fmt.Println("AGENT_LOOP_DB_PASS")
}

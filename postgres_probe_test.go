package probe

import (
	"context"
	"database/sql"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/url"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgconn"
	_ "github.com/jackc/pgx/v5/stdlib"
	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/wait"
)

//go:embed postgres-fixtures/001_create_records.sql
var createRecordsSQL string

//go:embed postgres-fixtures/002_add_verified.sql
var addVerifiedSQL string

//go:embed postgres-fixtures/seed.json
var seedJSON []byte

func TestPostgresIntegration(t *testing.T) {
	endpoints := make(map[string]bool)
	for cycle := 1; cycle <= 2; cycle++ {
		if !t.Run(fmt.Sprintf("cycle-%d", cycle), func(t *testing.T) {
			testPostgresCycle(t, cycle, endpoints)
		}) {
			return
		}
	}
	fmt.Println("RESULT postgres_integration=pass")
	fmt.Println("RESULT postgres_cycles=2")
	fmt.Println("RESULT postgres_negative_control=sqlstate-42703")
	fmt.Println("RESULT postgres_recovery=pass")
}

func testPostgresCycle(t *testing.T, cycle int, endpoints map[string]bool) {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 150*time.Second)
	defer cancel()
	container, err := testcontainers.GenericContainer(ctx, testcontainers.GenericContainerRequest{
		ContainerRequest: testcontainers.ContainerRequest{
			Image: "route-postgres:16-alpine",
			Name:  fmt.Sprintf("route-probe-postgres-%d", cycle),
			Env: map[string]string{
				"POSTGRES_USER":     "lab",
				"POSTGRES_PASSWORD": "synthetic-only",
				"POSTGRES_DB":       "lab",
			},
			ExposedPorts: []string{"5432/tcp"},
			WaitingFor: wait.ForLog("database system is ready to accept connections").
				WithOccurrence(2).WithStartupTimeout(90 * time.Second),
		},
		Started: true,
	})
	if err != nil {
		t.Fatal(err)
	}
	host, err := container.Host(ctx)
	if err != nil {
		t.Fatal(err)
	}
	port, err := container.MappedPort(ctx, "5432/tcp")
	if err != nil {
		t.Fatal(err)
	}
	endpoint := net.JoinHostPort(host, port.Port())
	if endpoints[endpoint] {
		t.Fatalf("Distinct live database containers reused endpoint %s", endpoint)
	}
	endpoints[endpoint] = true
	connection := url.URL{
		Scheme:   "postgres",
		User:     url.UserPassword("lab", "synthetic-only"),
		Host:     endpoint,
		Path:     "lab",
		RawQuery: "sslmode=disable&connect_timeout=10",
	}
	db, err := sql.Open("pgx", connection.String())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if err := db.Close(); err != nil {
			t.Errorf("Close database: %v", err)
		}
	})
	db.SetMaxOpenConns(1)
	if err := db.PingContext(ctx); err != nil {
		t.Fatal(err)
	}
	if _, err := db.ExecContext(ctx, createRecordsSQL); err != nil {
		t.Fatalf("Apply initial migration: %v", err)
	}
	var count int
	if err := db.QueryRowContext(ctx, "SELECT count(*) FROM lab_records").Scan(&count); err != nil {
		t.Fatal(err)
	}
	if count != 0 {
		t.Fatalf("New database contained %d unexpected rows", count)
	}
	var records []struct {
		ID      int    `json:"id"`
		Payload string `json:"payload"`
	}
	if err := json.Unmarshal(seedJSON, &records); err != nil {
		t.Fatal(err)
	}
	if len(records) != 2 {
		t.Fatalf("Expected two fixture records, got %d", len(records))
	}
	for _, record := range records {
		if _, err := db.ExecContext(ctx,
			"INSERT INTO lab_records (id, payload) VALUES ($1, $2)", record.ID, record.Payload,
		); err != nil {
			t.Fatal(err)
		}
		var payload string
		if err := db.QueryRowContext(ctx,
			"SELECT payload FROM lab_records WHERE id = $1", record.ID,
		).Scan(&payload); err != nil {
			t.Fatal(err)
		}
		if payload != record.Payload {
			t.Fatalf("Fixture mismatch: got %q, want %q", payload, record.Payload)
		}
	}
	const verifyQuery = "SELECT verified FROM lab_records WHERE id = $1"
	var verified bool
	err = db.QueryRowContext(ctx, verifyQuery, records[0].ID).Scan(&verified)
	var postgresError *pgconn.PgError
	if !errors.As(err, &postgresError) || postgresError.Code != "42703" {
		t.Fatalf("Negative control required SQLSTATE 42703, got %v", err)
	}
	if _, err := db.ExecContext(ctx, addVerifiedSQL); err != nil {
		t.Fatalf("Apply corrective migration: %v", err)
	}
	if err := db.QueryRowContext(ctx, verifyQuery, records[0].ID).Scan(&verified); err != nil {
		t.Fatalf("Repeat previously failing query: %v", err)
	}
	if !verified {
		t.Fatal("Corrective migration did not produce the expected value")
	}
	t.Logf("Cycle %d: migrations, two fixture records, SQLSTATE 42703, and recovery passed via %s", cycle, endpoint)
}

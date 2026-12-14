//go:build integration

package contract

import (
	"context"
	"fmt"
	"net"
	"os"
	"strconv"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/segmentio/kafka-go"
	"github.com/testcontainers/testcontainers-go"
	kafkacontainer "github.com/testcontainers/testcontainers-go/modules/kafka"
)

var kafkaBrokers []string

func startKafka(ctx context.Context) (testcontainers.Container, error) {
	container, err := kafkacontainer.Run(ctx, "confluentinc/confluent-local:7.8.0",
		testcontainers.WithLabels(map[string]string{"awf.contract": "true"}),
		testcontainers.WithEnv(map[string]string{
			"KAFKA_HEAP_OPTS":                 "-Xms256m -Xmx256m",
			"KAFKA_NUM_PARTITIONS":            "1",
			"KAFKA_AUTO_CREATE_TOPICS_ENABLE": "true",
		}),
	)
	if err != nil {
		return container, err
	}
	kafkaBrokers, err = container.Brokers(ctx)
	return container, err
}

func TestKafkaDatabaseRoundTrip(t *testing.T) {
	if os.Getenv("KAFKA_SERVICE") != "true" {
		t.Skip("Optional Kafka gate was not requested")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
	defer cancel()
	if len(kafkaBrokers) != 1 {
		t.Fatalf("Expected one synthetic broker, got %v", kafkaBrokers)
	}
	connection, err := kafka.DialContext(ctx, "tcp", kafkaBrokers[0])
	if err != nil {
		t.Fatal(err)
	}
	if err := connection.SetDeadline(time.Now().Add(15 * time.Second)); err != nil {
		connection.Close()
		t.Fatal(err)
	}
	brokers, err := connection.Brokers()
	connection.Close()
	if err != nil {
		t.Fatal(err)
	}
	if len(brokers) != 1 || net.JoinHostPort(brokers[0].Host, strconv.Itoa(brokers[0].Port)) != kafkaBrokers[0] {
		t.Fatalf("Advertised broker does not match the reachable mapped endpoint: %v", brokers)
	}
	fmt.Println("CONTRACT_KAFKA_ADVERTISED", kafkaBrokers[0])
	const topic = "contract-messages"
	const payload = "Mixed Case"
	leader, err := kafka.DialLeader(ctx, "tcp", kafkaBrokers[0], topic, 0)
	if err != nil {
		t.Fatal(err)
	}
	leader.Close()
	writer := &kafka.Writer{
		Addr: kafka.TCP(kafkaBrokers...), Topic: topic,
		AllowAutoTopicCreation: true,
	}
	defer writer.Close()
	if err := writer.WriteMessages(ctx, kafka.Message{Value: []byte(payload)}); err != nil {
		t.Fatal(err)
	}
	reader := kafka.NewReader(kafka.ReaderConfig{
		Brokers: kafkaBrokers, Topic: topic, Partition: 0,
		MinBytes: 1, MaxBytes: 1e6, StartOffset: kafka.FirstOffset,
	})
	defer reader.Close()
	message, err := reader.ReadMessage(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if string(message.Value) != payload {
		t.Fatalf("Kafka payload mismatch: %q", message.Value)
	}
	database, err := pgx.Connect(ctx, databaseURL)
	if err != nil {
		t.Fatal(err)
	}
	defer database.Close(ctx)
	if _, err := database.Exec(ctx, "CREATE TABLE kafka_records (payload text NOT NULL)"); err != nil {
		t.Fatal(err)
	}
	if _, err := database.Exec(ctx, "INSERT INTO kafka_records (payload) VALUES ($1)", string(message.Value)); err != nil {
		t.Fatal(err)
	}
	var stored string
	if err := database.QueryRow(ctx, "SELECT payload FROM kafka_records").Scan(&stored); err != nil {
		t.Fatal(err)
	}
	if stored != payload {
		t.Fatalf("Database payload mismatch after Kafka: %q", stored)
	}
	fmt.Println("CONTRACT_KAFKA_ROUNDTRIP_PASS")
}

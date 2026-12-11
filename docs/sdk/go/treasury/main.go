// Local treasury CLI transport using only the Go standard library.
// This source was not executed in the recorded environment: no Go language
// compiler was installed. Run with a real Go toolchain before relying on it.
package main

import (
    "bytes"
    "context"
    "encoding/json"
    "errors"
    "fmt"
    "io"
    "os"
    "os/exec"
    "path/filepath"
    "reflect"
    "time"
)

type boundedBuffer struct {
    buffer bytes.Buffer
    limit int
}

func (b *boundedBuffer) Write(p []byte) (int, error) {
    if b.buffer.Len()+len(p) > b.limit {
        return 0, errors.New("component output exceeds the configured bound")
    }
    return b.buffer.Write(p)
}

func run() error {
    python := os.Getenv("PRL_PYTHON")
    if python == "" { return errors.New("set PRL_PYTHON to the installed-wheel interpreter") }
    // Start from public-sdk/. No request field controls any command argument.
    source, err := os.Open(filepath.Join("fixtures", "treasury_limits.json"))
    if err != nil { return err }
    defer source.Close()
    input, err := io.ReadAll(io.LimitReader(source, 4*1024*1024+1))
    if err != nil { return err }
    if len(input) > 4*1024*1024 { return errors.New("input exceeds 4MiB") }
    ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    defer cancel()
    cmd := exec.CommandContext(ctx, python, "-I", "-m", "prl_treasury_concentration")
    cmd.Stdin = bytes.NewReader(input)
    stdout := &boundedBuffer{limit: 8*1024*1024}
    stderr := &boundedBuffer{limit: 4096}
    cmd.Stdout, cmd.Stderr = stdout, stderr
    if err := cmd.Run(); err != nil { return fmt.Errorf("local component failed: %w", err) }
    if stderr.buffer.Len() != 0 { return errors.New("unexpected component stderr") }
    var actual map[string]any
    if err := json.Unmarshal(stdout.buffer.Bytes(), &actual); err != nil { return err }
    expectedRaw, err := os.ReadFile(filepath.Join("fixtures", "treasury_limits_expected.json"))
    if err != nil { return err }
    var expected map[string]any
    if err := json.Unmarshal(expectedRaw, &expected); err != nil { return err }
    if !reflect.DeepEqual(actual, expected) { return errors.New("full golden response mismatch") }
    // Monetary/rational values in the contract are strings; never convert them
    // through float64 merely because the host language supports JSON numbers.
    result, ok := actual["result"].(map[string]any)
    if !ok || result["gross_exposure_base"] != "450" { return errors.New("unexpected exact total") }
    out, _ := json.Marshal(map[string]any{"status":"PASS", "example":"go-treasury-v1", "gross_exposure_base":"450"})
    fmt.Println(string(out))
    return nil
}

func main() {
    if err := run(); err != nil {
        fmt.Fprintln(os.Stderr, err)
        os.Exit(1)
    }
}

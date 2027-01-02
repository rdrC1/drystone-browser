// Package fetch downloads. Nothing here is trusted: the caller checks signatures, and File compares
// the checksum.
package fetch

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"time"

	"drystone/updater/internal/config"
)

// stall is how long a download may stand still.
const stall = time.Minute

var client = &http.Client{
	Transport: &http.Transport{
		Proxy:                 http.ProxyFromEnvironment,
		DialContext:           (&net.Dialer{Timeout: 30 * time.Second}).DialContext,
		TLSHandshakeTimeout:   30 * time.Second,
		ResponseHeaderTimeout: stall,
		ForceAttemptHTTP2:     true,
		// A packed answer could grow beyond all limits.
		DisableCompression: true,
	},
	CheckRedirect: func(request *http.Request, via []*http.Request) error {
		if len(via) > 5 {
			return errors.New("too many redirects")
		}
		return allowed(request)
	},
}

func allowed(request *http.Request) error {
	if request.URL.Scheme != "https" && !config.AllowHTTP {
		return fmt.Errorf("%s is not encrypted", request.URL.Redacted())
	}
	return nil
}

func get(ctx context.Context, address string, from int64) (*http.Response, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, address, nil)
	if err != nil {
		return nil, err
	}
	if err := allowed(request); err != nil {
		return nil, err
	}
	// The same for everybody: servers learn nothing about the system or the installed version.
	request.Header.Set("User-Agent", "Drystone")
	if from > 0 {
		request.Header.Set("Range", fmt.Sprintf("bytes=%d-", from))
	}
	return client.Do(request)
}

// Small returns a small file.
func Small(ctx context.Context, address string, limit int64) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, 2*stall)
	defer cancel()
	response, err := get(ctx, address, 0)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("the server answered %s", response.Status)
	}
	data, err := io.ReadAll(io.LimitReader(response.Body, limit+1))
	if err == nil && int64(len(data)) > limit {
		err = errors.New("the answer is too long")
	}
	return data, err
}

// ErrChanged means that the file is not the one that was signed.
var ErrChanged = errors.New("the downloaded file is not the one that was signed")

// File downloads to path, or continues there. It only succeeds if size and checksum are right, and
// deletes what has the wrong content.
func File(ctx context.Context, address, path string, size int64, sum string) error {
	file, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return err
	}
	defer file.Close()
	have, err := file.Seek(0, io.SeekEnd)
	if err != nil {
		return err
	}
	if have > size {
		have = 0
	}
	if have < size {
		if err := load(ctx, address, file, have, size); err != nil {
			return err
		}
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return err
	}
	hash := sha256.New()
	length, err := io.Copy(hash, file)
	if err != nil {
		return err
	}
	if length != size || hex.EncodeToString(hash.Sum(nil)) != sum {
		file.Close()
		os.Remove(path)
		return ErrChanged
	}
	return file.Sync()
}

func load(ctx context.Context, address string, file *os.File, have, size int64) error {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	response, err := get(ctx, address, have)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	switch response.StatusCode {
	case http.StatusPartialContent:
		var from int64
		if _, err := fmt.Sscanf(response.Header.Get("Content-Range"), "bytes %d-", &from); err != nil || from != have {
			return errors.New("the server sent another part than the one asked for")
		}
	case http.StatusOK:
		have = 0
	default:
		return fmt.Errorf("the server answered %s", response.Status)
	}
	if err := file.Truncate(have); err != nil {
		return err
	}
	if _, err := file.Seek(have, io.SeekStart); err != nil {
		return err
	}
	watchdog := time.AfterFunc(stall, cancel)
	defer watchdog.Stop()
	// One byte more than announced is enough to notice a file that is too long.
	body := io.LimitReader(response.Body, size-have+1)
	_, err = io.Copy(file, readerFunc(func(buffer []byte) (int, error) {
		n, err := body.Read(buffer)
		watchdog.Reset(stall)
		return n, err
	}))
	return err
}

type readerFunc func([]byte) (int, error)

func (f readerFunc) Read(buffer []byte) (int, error) { return f(buffer) }

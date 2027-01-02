// Package archive unpacks the browser.
package archive

import (
	"archive/tar"
	"bufio"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"strings"

	"github.com/ulikunitz/xz"
)

// Unpack writes the content of the archive's only top folder into the new folder target.
func Unpack(file, target string, limit int64) error {
	source, err := os.Open(file)
	if err != nil {
		return err
	}
	defer source.Close()
	unpacked, err := xz.NewReader(bufio.NewReaderSize(source, 1<<20))
	if err != nil {
		return err
	}
	if err := os.Mkdir(target, 0o755); err != nil {
		return err
	}
	// Names that lead out of the folder are refused by os.Root.
	root, err := os.OpenRoot(target)
	if err != nil {
		return err
	}
	defer root.Close()

	top := ""
	// Padding and headers of the archive come on top of the content.
	reader := tar.NewReader(io.LimitReader(unpacked, limit+limit/10+(1<<20)))
	for {
		entry, err := reader.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			return err
		}
		name := strings.TrimPrefix(path.Clean(entry.Name), "./")
		first, rest, _ := strings.Cut(name, "/")
		if top == "" {
			top = first
		}
		if first != top || first == ".." || first == "." || first == "" {
			return fmt.Errorf("unexpected name in the archive: %q", entry.Name)
		}
		switch entry.Typeflag {
		case tar.TypeDir:
			if rest != "" {
				if err := root.MkdirAll(rest, 0o755); err != nil {
					return err
				}
			}
		case tar.TypeReg:
			if rest == "" {
				return fmt.Errorf("unexpected name in the archive: %q", entry.Name)
			}
			if err := write(root, rest, entry.FileInfo().Mode(), reader); err != nil {
				return err
			}
		default:
			return fmt.Errorf("the archive has something else than files and folders: %q", entry.Name)
		}
	}
	if top == "" {
		return errors.New("the archive is empty")
	}
	// tar stops reading at its end mark. The checksum of the xz file comes after it.
	_, err = io.Copy(io.Discard, io.LimitReader(unpacked, 1<<20))
	return err
}

func write(root *os.Root, name string, mode os.FileMode, content io.Reader) error {
	if err := root.MkdirAll(path.Dir(name), 0o755); err != nil {
		return err
	}
	// Nothing but "may be started" is taken over: no setuid, and nobody else can write.
	permissions := os.FileMode(0o644)
	if mode&0o100 != 0 {
		permissions = 0o755
	}
	file, err := root.OpenFile(name, os.O_CREATE|os.O_EXCL|os.O_WRONLY, permissions)
	if err != nil {
		return err
	}
	_, err = io.Copy(file, content)
	return errors.Join(err, file.Sync(), file.Close())
}

package profile

import (
	"encoding/binary"
	"errors"
	"io"
	"os"
	"strconv"
)

var errFormat = errors.New("not a database that we can read")

// format returns two numbers that Chromium keeps in the table "meta" of each database: the version
// of its format, and the oldest version that a browser must know to use it. An older browser throws
// the whole database away.
func format(path string) (version, compatible int, err error) {
	file, err := os.Open(path)
	if err != nil {
		return 0, 0, err
	}
	defer file.Close()
	head := make([]byte, 100)
	if _, err := io.ReadFull(file, head); err != nil || string(head[:16]) != "SQLite format 3\x00" {
		return 0, 0, errFormat
	}
	size := int(binary.BigEndian.Uint16(head[16:]))
	if size == 1 {
		size = 65536
	}
	if size < 512 {
		return 0, 0, errFormat
	}
	database := reader{file: file, size: size}
	root := 0
	err = database.rows(1, 0, func(row []string) {
		if len(row) >= 4 && row[0] == "table" && row[1] == "meta" {
			root, _ = strconv.Atoi(row[3])
		}
	})
	if err != nil || root == 0 {
		return 0, 0, errFormat
	}
	err = database.rows(root, 0, func(row []string) {
		if len(row) < 2 {
			return
		}
		switch number, _ := strconv.Atoi(row[1]); row[0] {
		case "version":
			version = number
		case "last_compatible_version":
			compatible = number
		}
	})
	if err != nil || version == 0 || compatible == 0 {
		return 0, 0, errFormat
	}
	return version, compatible, nil
}

// reader walks through tables. https://www.sqlite.org/fileformat2.html
type reader struct {
	file  *os.File
	size  int
	pages int
}

func (r *reader) rows(number, depth int, visit func([]string)) error {
	r.pages++
	if number < 1 || depth > 10 || r.pages > 10000 {
		return errFormat
	}
	page := make([]byte, r.size)
	if _, err := r.file.ReadAt(page, int64(number-1)*int64(r.size)); err != nil {
		return errFormat
	}
	start := 0
	if number == 1 {
		start = 100
	}
	kind, cells := page[start], int(binary.BigEndian.Uint16(page[start+3:]))
	list := start + 8
	if kind == 5 {
		list += 4
	} else if kind != 13 {
		return errFormat
	}
	if list+2*cells > r.size {
		return errFormat
	}
	for i := range cells {
		cell := int(binary.BigEndian.Uint16(page[list+2*i:]))
		if cell+4 > r.size {
			return errFormat
		}
		if kind == 5 {
			if err := r.rows(int(binary.BigEndian.Uint32(page[cell:])), depth+1, visit); err != nil {
				return err
			}
			continue
		}
		rest := page[cell:]
		_, rest = varint(rest) // length
		_, rest = varint(rest) // row id
		visit(record(rest))
	}
	if kind == 5 {
		return r.rows(int(binary.BigEndian.Uint32(page[start+8:])), depth+1, visit)
	}
	return nil
}

// record returns the columns at the start of a row, as far as they lie within its page.
func record(data []byte) (columns []string) {
	length, types := varint(data)
	if length > uint64(len(data)) {
		return nil
	}
	types = types[:max(0, len(types)-(len(data)-int(length)))]
	values := data[length:]
	for len(types) > 0 {
		var kind uint64
		kind, types = varint(types)
		width := uint64(0)
		switch {
		case kind >= 12:
			width = (kind - 12) / 2
		case kind >= 1 && kind <= 7:
			width = []uint64{1, 2, 3, 4, 6, 8, 8}[kind-1]
		}
		if width > uint64(len(values)) {
			return columns
		}
		value := values[:width]
		values = values[width:]
		switch {
		case kind >= 12:
			columns = append(columns, string(value))
		case kind == 9:
			columns = append(columns, "1")
		default:
			number := uint64(0)
			for _, b := range value {
				number = number<<8 | uint64(b)
			}
			columns = append(columns, strconv.FormatUint(number, 10))
		}
	}
	return columns
}

func varint(data []byte) (value uint64, rest []byte) {
	for i, b := range data {
		if i == 8 {
			return value<<8 | uint64(b), data[9:]
		}
		value = value<<7 | uint64(b&0x7f)
		if b < 0x80 {
			return value, data[i+1:]
		}
	}
	return 0, nil
}

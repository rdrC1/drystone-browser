// Copyright 2027 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef DRYSTONE_DESKTOP_SAFE_BROWSING_DANGER_LIST_H_
#define DRYSTONE_DESKTOP_SAFE_BROWSING_DANGER_LIST_H_

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string_view>
#include <vector>

// The list of dangerous sites, read from the file that scripts/pack_danger_list.py
// makes and describes. The phone app has the same in Java
// (safe_browsing/java/.../DangerList.java). It uses nothing of Chromium, so that
// desktop/tests can run it anywhere.
//
// The file comes from the network, so nothing in it is trusted: whatever it
// contains, a lookup only reads inside the file and ends after a few steps.

namespace drystone {

class DangerList {
 public:
  // About four times the size of today's list.
  static constexpr size_t kMaxBytes = 16 * 1024 * 1024;

  DangerList(DangerList&&);
  DangerList& operator=(DangerList&&);
  ~DangerList();

  // Unpacks a downloaded file. Empty if it cannot be unpacked.
  static std::optional<std::vector<uint8_t>> Unpack(
      const std::vector<uint8_t>& packed);

  // Opens an unpacked list without checking all of it. Empty if it cannot be used.
  static std::optional<DangerList> Open(std::vector<uint8_t> data);

  // Checks all of a list that was just downloaded.
  bool Verify() const;

  // Whether a host, or a domain that it belongs to, is on the list. The host
  // must be in the form that a parsed address has: lower case, no port.
  bool Contains(std::string_view host) const;

  // Whether the time of this list is wrong, or the clock of the computer.
  bool IsFromTheFuture(int64_t now_seconds) const;

  // Whether this list may take the place of |old|, which can be null.
  bool MayReplace(const DangerList* old, int64_t now_seconds) const;

  // When the list was made, in seconds since 1970.
  int64_t made() const { return made_; }

  // The unpacked file, to keep it on disk.
  const std::vector<uint8_t>& data() const { return data_; }

 private:
  DangerList(std::vector<uint8_t> data, int64_t made, uint32_t count);

  bool ContainsExactly(std::string_view domain) const;
  uint32_t BucketStart(uint32_t bucket) const;
  uint32_t Entry(uint32_t i) const;

  std::vector<uint8_t> data_;
  int64_t made_;
  uint32_t count_;
};

}  // namespace drystone

#endif  // DRYSTONE_DESKTOP_SAFE_BROWSING_DANGER_LIST_H_

// Copyright 2027 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifdef UNSAFE_BUFFERS_BUILD
// Reads a binary format by position. Every position is checked against the size
// of the file first.
#pragma allow_unsafe_buffers
#endif

#include "danger_list.h"

#include <openssl/sha.h>

#include <algorithm>
#include <cstring>
#include <utility>

#if __has_include("third_party/zlib/zlib.h")
#include "third_party/zlib/zlib.h"
#else
#include <zlib.h>
#endif

namespace drystone {

namespace {

// No name in the internet is longer.
constexpr size_t kMaxHostLength = 253;
// Clocks differ, but no list is made after tomorrow.
constexpr int64_t kMaxAheadSeconds = 24 * 3600;

constexpr char kMagic[] = "DRYSITE1";
constexpr size_t kHeaderBytes = 20;
constexpr uint32_t kBuckets = 65536;
constexpr size_t kEntriesStart = kHeaderBytes + (kBuckets + 1) * 4;
constexpr size_t kChecksumBytes = 32;

uint32_t ReadBig32(const uint8_t* p) {
  return uint32_t{p[0]} << 24 | uint32_t{p[1]} << 16 | uint32_t{p[2]} << 8 |
         uint32_t{p[3]};
}

}  // namespace

// static
std::optional<std::vector<uint8_t>> DangerList::Unpack(
    const std::vector<uint8_t>& packed) {
  if (packed.empty() || packed.size() > kMaxBytes) {
    return std::nullopt;
  }
  z_stream stream = {};
  if (inflateInit(&stream) != Z_OK) {
    return std::nullopt;
  }
  stream.next_in = const_cast<Bytef*>(packed.data());
  stream.avail_in = static_cast<uInt>(packed.size());

  std::vector<uint8_t> data;
  std::vector<uint8_t> buffer(64 * 1024);
  int result = Z_OK;
  while (result == Z_OK) {
    stream.next_out = buffer.data();
    stream.avail_out = static_cast<uInt>(buffer.size());
    result = inflate(&stream, Z_NO_FLUSH);
    const size_t n = buffer.size() - stream.avail_out;
    if (data.size() + n > kMaxBytes) {
      result = Z_MEM_ERROR;
      break;
    }
    data.insert(data.end(), buffer.begin(), buffer.begin() + n);
  }
  const bool complete = result == Z_STREAM_END && stream.avail_in == 0;
  inflateEnd(&stream);
  if (!complete) {
    return std::nullopt;
  }
  return data;
}

DangerList::DangerList(std::vector<uint8_t> data, int64_t made, uint32_t count)
    : data_(std::move(data)), made_(made), count_(count) {}

DangerList::DangerList(DangerList&&) = default;
DangerList& DangerList::operator=(DangerList&&) = default;
DangerList::~DangerList() = default;

// static
std::optional<DangerList> DangerList::Open(std::vector<uint8_t> data) {
  if (data.size() < kEntriesStart + kChecksumBytes || data.size() > kMaxBytes ||
      std::memcmp(data.data(), kMagic, 8) != 0) {
    return std::nullopt;
  }
  const uint64_t made = uint64_t{ReadBig32(&data[8])} << 32 | ReadBig32(&data[12]);
  const uint32_t count = ReadBig32(&data[16]);
  // A time before 1970 or far away would overflow the comparisons.
  if (made > uint64_t{1} << 40 || count == 0 ||
      data.size() != kEntriesStart + uint64_t{count} * 4 + kChecksumBytes) {
    return std::nullopt;
  }
  return DangerList(std::move(data), static_cast<int64_t>(made), count);
}

bool DangerList::Verify() const {
  uint8_t digest[SHA256_DIGEST_LENGTH];
  const size_t content = data_.size() - kChecksumBytes;
  SHA256(data_.data(), content, digest);
  if (std::memcmp(digest, data_.data() + content, kChecksumBytes) != 0) {
    return false;
  }
  if (BucketStart(0) != 0 || BucketStart(kBuckets) != count_) {
    return false;
  }
  for (uint32_t bucket = 0; bucket < kBuckets; bucket++) {
    const uint32_t end = BucketStart(bucket + 1);
    if (BucketStart(bucket) > end) {
      return false;
    }
    for (uint32_t i = BucketStart(bucket) + 1; i < end; i++) {
      if (Entry(i - 1) >= Entry(i)) {
        return false;
      }
    }
  }
  return true;
}

bool DangerList::Contains(std::string_view host) const {
  if (host.ends_with('.')) {
    host.remove_suffix(1);
  }
  if (host.size() > kMaxHostLength) {
    return false;
  }
  while (host.find('.') != std::string_view::npos) {
    if (ContainsExactly(host)) {
      return true;
    }
    host.remove_prefix(host.find('.') + 1);
  }
  return false;
}

bool DangerList::ContainsExactly(std::string_view domain) const {
  uint8_t hash[SHA256_DIGEST_LENGTH];
  SHA256(reinterpret_cast<const uint8_t*>(domain.data()), domain.size(), hash);
  const uint32_t bucket = uint32_t{hash[0]} << 8 | hash[1];
  const uint32_t wanted = ReadBig32(hash + 2);
  uint32_t low = BucketStart(bucket);
  uint32_t high = BucketStart(bucket + 1);
  while (low < high) {
    const uint32_t middle = low + (high - low) / 2;
    const uint32_t entry = Entry(middle);
    if (entry == wanted) {
      return true;
    }
    if (entry < wanted) {
      low = middle + 1;
    } else {
      high = middle;
    }
  }
  return false;
}

bool DangerList::IsFromTheFuture(int64_t now_seconds) const {
  return made_ > now_seconds + kMaxAheadSeconds;
}

bool DangerList::MayReplace(const DangerList* old, int64_t now_seconds) const {
  if (IsFromTheFuture(now_seconds)) {
    return false;
  }
  return !old || old->IsFromTheFuture(now_seconds) || made_ >= old->made_;
}

uint32_t DangerList::BucketStart(uint32_t bucket) const {
  return std::min(count_, ReadBig32(&data_[kHeaderBytes + bucket * 4]));
}

uint32_t DangerList::Entry(uint32_t i) const {
  return ReadBig32(&data_[kEntriesStart + size_t{i} * 4]);
}

}  // namespace drystone

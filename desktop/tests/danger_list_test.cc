// Copyright 2027 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

// Run by desktop/tests/test_danger_list.py with a packed list and the names it
// was made of.

#include <openssl/sha.h>
#include <zlib.h>

#include <chrono>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <random>
#include <string>
#include <vector>

#include "danger_list.h"

using drystone::DangerList;
using Bytes = std::vector<uint8_t>;

namespace {

int failures = 0;

void Check(bool ok, const std::string& what) {
  std::printf("%s: %s\n", ok ? "ok" : "FAILED", what.c_str());
  failures += !ok;
}

Bytes Read(const char* path) {
  std::ifstream in(path, std::ios::binary);
  return Bytes(std::istreambuf_iterator<char>(in), {});
}

Bytes Pack(const Bytes& data) {
  uLongf size = compressBound(data.size());
  Bytes out(size);
  compress(out.data(), &size, data.data(), data.size());
  out.resize(size);
  return out;
}

Bytes WithChecksum(Bytes data) {
  SHA256(data.data(), data.size() - 32, data.data() + data.size() - 32);
  return data;
}

Bytes Replace(Bytes data, size_t at, uint8_t value) {
  data[at] = value;
  return data;
}

void Refuses(const std::string& what, const Bytes& data) {
  auto list = DangerList::Open(data);
  Check(!list || !list->Verify(), "refuses " + what);
}

}  // namespace

int main(int, char** argv) {
  const Bytes good = Read(argv[1]);
  std::vector<std::string> names;
  std::ifstream in(argv[2]);
  for (std::string line; std::getline(in, line);) {
    names.push_back(line);
  }
  auto list = DangerList::Open(good);
  if (!list || names.empty()) {
    Check(false, "opens the list and the names");
    return 1;
  }
  Check(list->Verify(), "the list is complete");

  int missed = 0;
  for (const auto& name : names) {
    missed += !list->Contains(name) || !list->Contains("login." + name + ".");
  }
  Check(missed == 0, std::to_string(names.size()) +
                         " listed names and their subdomains, missed " +
                         std::to_string(missed));

  std::mt19937_64 random(1);
  int wrong = 0;
  for (int i = 0; i < 300000; i++) {
    wrong += list->Contains("www." + std::to_string(random()) + ".com");
  }
  Check(wrong == 0, "300,000 names that are not listed, wrongly found " +
                        std::to_string(wrong));
  for (const char* name :
       {"", ".", "..", "com", "localhost", "192.168.0.1", "[::1]"}) {
    Check(!list->Contains(name), std::string("not found: '") + name + "'");
  }
  Check(!list->Contains("x" + names[0]), "a longer name is another site");

  std::string longest;
  for (int i = 0; i < 400000; i++) {
    longest += "a.";
  }
  const auto begin = std::chrono::steady_clock::now();
  Check(!list->Contains(longest + names[0]), "a name that is too long");
  Check(list->Contains(names[0]), "a listed name after it");
  Check(std::chrono::steady_clock::now() - begin < std::chrono::milliseconds(100),
        "both answers within 0.1 s");

  const int64_t day = 24 * 3600;
  Check(!list->IsFromTheFuture(list->made()), "a list made now");
  Check(!list->IsFromTheFuture(list->made() - day / 2), "a clock a bit late");
  Check(list->IsFromTheFuture(list->made() - 2 * day), "a list from the future");
  Check(list->MayReplace(nullptr, list->made()), "the first list is taken");
  Check(list->MayReplace(&*list, list->made()), "the same age is taken");
  auto older = DangerList::Open(Replace(good, 15, good[15] - 1));
  Check(older && !older->MayReplace(&*list, list->made()),
        "an older list is not taken");

  Refuses("an empty file", {});
  Refuses("a file that was cut off", Bytes(good.begin(), good.end() - 1));
  Refuses("half a file", Bytes(good.begin(), good.begin() + good.size() / 2));
  Refuses("a web page", Bytes(500000, '<'));

  const Bytes packed = Pack(good);
  Check(DangerList::Unpack(packed) == good, "unpacks a file");
  Check(!DangerList::Unpack({}), "cannot unpack an empty file");
  Check(!DangerList::Unpack(Bytes(packed.begin(), packed.begin() + packed.size() / 2)),
        "cannot unpack a file that was cut off");
  Bytes more = packed;
  more.push_back('x');
  Check(!DangerList::Unpack(more), "cannot unpack a file with more after it");
  Check(!DangerList::Unpack(Pack(Bytes(200000000))),
        "cannot unpack a file that gets too long");
  Check(!DangerList::Unpack(good), "cannot unpack a file that is not packed");
  int accepted = 0;
  for (int i = 0; i < 300; i++) {
    Bytes damaged = packed;
    damaged[random() % damaged.size()] ^= 1 + random() % 255;
    auto data = DangerList::Unpack(damaged);
    if (!data || *data == good) {
      continue;
    }
    auto other = DangerList::Open(*data);
    accepted += other && other->Verify();
  }
  Check(accepted == 0, "300 damaged packed files");

  Refuses("a file with one changed bit",
          Replace(good, good.size() / 2, good[good.size() / 2] ^ 1));
  Refuses("another format", WithChecksum(Replace(good, 7, '2')));
  Refuses("an index that goes backwards",
          WithChecksum(Replace(good, 20 + 400, 0x7F)));
  Refuses("a wrong number of entries",
          WithChecksum(Replace(good, 19, good[19] + 1)));

  Bytes noise = good;
  for (size_t i = 20; i < noise.size(); i++) {
    noise[i] = static_cast<uint8_t>(random());
  }
  auto hostile = DangerList::Open(noise);
  if (hostile) {
    for (int i = 0; i < 100000; i++) {
      hostile->Contains("a" + std::to_string(i) + ".example.com");
    }
  }
  Check(hostile.has_value(), "a file full of noise breaks nothing");
  return failures ? 1 : 0;
}

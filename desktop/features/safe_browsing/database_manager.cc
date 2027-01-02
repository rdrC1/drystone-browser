// Copyright 2027 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "drystone/desktop/safe_browsing/database_manager.h"

#include <utility>

#include "base/files/file_util.h"
#include "base/files/important_file_writer.h"
#include "base/functional/bind.h"
#include "base/logging.h"
#include "base/task/sequenced_task_runner.h"
#include "base/task/thread_pool.h"
#include "drystone/desktop/safe_browsing/danger_list.h"
#include "net/base/load_flags.h"
#include "net/http/http_response_headers.h"
#include "net/traffic_annotation/network_traffic_annotation.h"
#include "services/network/public/cpp/resource_request.h"
#include "services/network/public/cpp/shared_url_loader_factory.h"
#include "services/network/public/cpp/simple_url_loader.h"
#include "services/network/public/mojom/url_response_head.mojom.h"
#include "url/gurl.h"

namespace drystone {

namespace {

constexpr std::array<const char*, 2> kNames = {"sites", "new"};
constexpr std::array<const char*, 2> kAddresses = {
    "https://raw.githubusercontent.com/rdrC1/drystone-browser/"
    "dangerous-sites/sites.bin.z",
    "https://raw.githubusercontent.com/rdrC1/drystone-browser/"
    "dangerous-sites-new/new.bin.z",
};
// Android can wake the phone app a little early, so the same times as there.
constexpr base::TimeDelta kWakeEvery = base::Minutes(30);
constexpr base::TimeDelta kCheckEvery = base::Minutes(150);

constexpr net::NetworkTrafficAnnotationTag kAnnotation =
    net::DefineNetworkTrafficAnnotation("drystone_danger_list", R"(
        semantics {
          sender: "Drystone danger list"
          description: "Downloads the public list of dangerous sites."
          trigger: "Every few hours while warnings are on."
          data: "None. Everybody gets the same file."
          destination: OTHER
          destination_other: "The project's repository on GitHub."
        }
        policy {
          cookies_allowed: NO
          setting: "Settings > Privacy and security > Security."
          policy_exception_justification: "Not a Chrome function."
        })");

base::FilePath PathOf(const base::FilePath& folder,
                      size_t index,
                      const char* ending) {
  return folder.AppendASCII(std::string(kNames[index]) + ending);
}

std::unique_ptr<DangerList> OpenList(std::vector<uint8_t> data) {
  std::optional<DangerList> list = DangerList::Open(std::move(data));
  if (!list || !list->Verify()) {
    return nullptr;
  }
  return std::make_unique<DangerList>(std::move(*list));
}

// Runs where reading files is allowed.
std::unique_ptr<DangerList> Unpack(const base::FilePath& path) {
  std::optional<std::vector<uint8_t>> packed;
  std::optional<int64_t> size = base::GetFileSize(path);
  if (size && *size <= static_cast<int64_t>(DangerList::kMaxBytes)) {
    packed = base::ReadFileToBytes(path);
  }
  base::DeleteFile(path);
  if (!packed) {
    return nullptr;
  }
  std::optional<std::vector<uint8_t>> data = DangerList::Unpack(*packed);
  return data ? OpenList(std::move(*data)) : nullptr;
}

void Keep(const base::FilePath& folder,
          size_t index,
          std::string content,
          std::string etag) {
  if (!base::CreateDirectory(folder) ||
      !base::ImportantFileWriter::WriteFileAtomically(
          PathOf(folder, index, ".bin"), content)) {
    LOG(WARNING) << "The list of dangerous sites could not be kept";
    return;
  }
  base::ImportantFileWriter::WriteFileAtomically(PathOf(folder, index, ".etag"),
                                                 etag);
}

}  // namespace

struct DatabaseManager::Loaded {
  Loaded();
  Loaded(Loaded&&);
  ~Loaded();

  std::unique_ptr<DangerList> list;
  std::string etag;
};

DatabaseManager::Loaded::Loaded() = default;
DatabaseManager::Loaded::Loaded(Loaded&&) = default;
DatabaseManager::Loaded::~Loaded() = default;

DatabaseManager::File::File() = default;
DatabaseManager::File::~File() = default;

DatabaseManager::DatabaseManager(
    scoped_refptr<base::SequencedTaskRunner> ui_task_runner,
    const base::FilePath& folder)
    : safe_browsing::SafeBrowsingDatabaseManager(std::move(ui_task_runner)),
      folder_(folder) {}

DatabaseManager::~DatabaseManager() = default;

void DatabaseManager::StartOnUIThread(
    scoped_refptr<network::SharedURLLoaderFactory> url_loader_factory,
    const safe_browsing::SBProtocolConfig& config) {
  // Not the parent's: it only prepares questions to Google.
  url_loader_factory_ = std::move(url_loader_factory);
  if (loading_ || timer_.IsRunning()) {
    return;
  }
  loading_ = true;
  base::ThreadPool::PostTaskAndReplyWithResult(
      FROM_HERE, {base::MayBlock(), base::TaskPriority::USER_BLOCKING},
      base::BindOnce(
          [](base::FilePath folder) {
            std::vector<Loaded> loaded(kFiles);
            for (size_t i = 0; i < kFiles; i++) {
              std::optional<std::vector<uint8_t>> data =
                  base::ReadFileToBytes(PathOf(folder, i, ".bin"));
              if (data) {
                loaded[i].list = OpenList(std::move(*data));
              }
              // Without the list, its mark would keep us from fetching it again.
              if (loaded[i].list) {
                base::ReadFileToString(PathOf(folder, i, ".etag"),
                                       &loaded[i].etag);
              }
            }
            return loaded;
          },
          folder_),
      base::BindOnce(&DatabaseManager::OnLoaded, weak_factory_.GetWeakPtr()));
}

void DatabaseManager::OnLoaded(std::vector<Loaded> loaded) {
  loading_ = false;
  for (size_t i = 0; i < kFiles; i++) {
    files_[i].list = std::move(loaded[i].list);
    files_[i].etag = std::move(loaded[i].etag);
  }
  AnswerWaiting();
  CheckForNewLists();
  timer_.Start(FROM_HERE, kWakeEvery,
               base::BindRepeating(&DatabaseManager::CheckForNewLists,
                                   base::Unretained(this)));
}

void DatabaseManager::CheckForNewLists() {
  for (size_t i = 0; i < kFiles; i++) {
    File& file = files_[i];
    if (!file.loader && (file.checked.is_null() ||
                         base::TimeTicks::Now() - file.checked >= kCheckEvery)) {
      Download(i);
    }
  }
}

void DatabaseManager::Download(size_t index) {
  File& file = files_[index];
  auto request = std::make_unique<network::ResourceRequest>();
  request->url = GURL(kAddresses[index]);
  request->credentials_mode = network::mojom::CredentialsMode::kOmit;
  request->load_flags = net::LOAD_DISABLE_CACHE;
  // The default names the version of the browser and the system.
  request->headers.SetHeader("User-Agent", "Drystone");
  if (!file.etag.empty()) {
    request->headers.SetHeader("If-None-Match", file.etag);
  }
  file.loader =
      network::SimpleURLLoader::Create(std::move(request), kAnnotation);
  file.loader->DownloadToTempFile(
      url_loader_factory_.get(),
      base::BindOnce(&DatabaseManager::OnDownloaded, base::Unretained(this),
                     index),
      DangerList::kMaxBytes);
}

void DatabaseManager::OnDownloaded(size_t index, base::FilePath downloaded) {
  File& file = files_[index];
  std::unique_ptr<network::SimpleURLLoader> loader = std::move(file.loader);
  const network::mojom::URLResponseHead* head = loader->ResponseInfo();
  const int code =
      head && head->headers ? head->headers->response_code() : 0;
  // 304: we have this one already. An error status leaves no file.
  if (code == 304 || (code == 200 && !downloaded.empty())) {
    file.checked = base::TimeTicks::Now();
  }
  if (downloaded.empty()) {
    return;
  }
  std::string etag =
      head->headers->GetNormalizedHeader("etag").value_or(std::string());
  base::ThreadPool::PostTaskAndReplyWithResult(
      FROM_HERE, {base::MayBlock()}, base::BindOnce(&Unpack, downloaded),
      base::BindOnce(&DatabaseManager::OnUnpacked, weak_factory_.GetWeakPtr(),
                     index, std::move(etag)));
}

void DatabaseManager::OnUnpacked(size_t index,
                                 std::string etag,
                                 std::unique_ptr<DangerList> list) {
  File& file = files_[index];
  const int64_t now =
      static_cast<int64_t>(base::Time::Now().InSecondsFSinceUnixEpoch());
  if (!list || !list->MayReplace(file.list.get(), now)) {
    return;
  }
  const std::vector<uint8_t>& data = list->data();
  base::ThreadPool::PostTask(
      FROM_HERE, {base::MayBlock(), base::TaskShutdownBehavior::BLOCK_SHUTDOWN},
      base::BindOnce(&Keep, folder_, index,
                     std::string(data.begin(), data.end()), etag));
  file.list = std::move(list);
  file.etag = std::move(etag);
  NotifyDatabaseUpdateFinished();
}

bool DatabaseManager::IsListed(const GURL& url) const {
  for (const File& file : files_) {
    if (file.list && file.list->Contains(url.host())) {
      return true;
    }
  }
  return false;
}

bool DatabaseManager::CheckBrowseUrl(
    const GURL& url,
    const safe_browsing::SBThreatTypeSet& threat_types,
    Client* client,
    safe_browsing::CheckBrowseUrlType check_type) {
  if (!threat_types.Has(
          safe_browsing::SBThreatType::SB_THREAT_TYPE_URL_PHISHING) ||
      !CanCheckUrl(url) || (!loading_ && !IsListed(url))) {
    return true;
  }
  pending_[client] = url;
  if (!loading_) {
    // The caller expects the answer after this function has returned.
    // No pointer to the caller goes with the task: the caller may cancel the
    // check and be gone before the task runs.
    ui_task_runner()->PostTask(FROM_HERE,
                               base::BindOnce(&DatabaseManager::AnswerWaiting,
                                              weak_factory_.GetWeakPtr()));
  }
  return false;
}

void DatabaseManager::AnswerWaiting() {
  // One at a time: an answer can lead to other checks being cancelled.
  while (!pending_.empty()) {
    auto it = pending_.begin();
    Client* client = it->first;
    const GURL url = it->second;
    pending_.erase(it);
    client->OnCheckBrowseUrlResult(
        url, IsListed(url)
                 ? safe_browsing::SBThreatType::SB_THREAT_TYPE_URL_PHISHING
                 : safe_browsing::SBThreatType::SB_THREAT_TYPE_SAFE);
  }
}

void DatabaseManager::CancelCheck(Client* client) {
  pending_.erase(client);
}

void DatabaseManager::StopOnUIThread(bool shutdown) {
  timer_.Stop();
  for (File& file : files_) {
    file.loader.reset();
    file.checked = base::TimeTicks();
  }
  weak_factory_.InvalidateWeakPtrs();
  loading_ = false;
  // Those who still wait hear that nothing was found.
  std::map<raw_ptr<Client>, GURL> waiting = std::exchange(pending_, {});
  for (const auto& [client, url] : waiting) {
    client->OnCheckBrowseUrlResult(
        url, safe_browsing::SBThreatType::SB_THREAT_TYPE_SAFE);
  }
  safe_browsing::SafeBrowsingDatabaseManager::StopOnUIThread(shutdown);
}

bool DatabaseManager::CanCheckUrl(const GURL& url) const {
  return url.SchemeIsHTTPOrHTTPS() || url.SchemeIsWSOrWSS();
}

bool DatabaseManager::IsDatabaseReady() const {
  return !loading_ && (files_[0].list || files_[1].list);
}

// The lists have nothing about the rest, so the answer is always that nothing
// was found.

bool DatabaseManager::CheckNotificationAbuseUrl(const GURL& url,
                                                Client* client) {
  return true;
}

bool DatabaseManager::CancelNotificationAbuseCheck(Client* client) {
  return true;
}

safe_browsing::AsyncMatch DatabaseManager::CheckCsdAllowlistUrl(
    const GURL& url,
    Client* client) {
  // A match means: look no further.
  return safe_browsing::AsyncMatch::MATCH;
}

bool DatabaseManager::CheckDownloadUrl(const std::vector<GURL>& url_chain,
                                       Client* client) {
  return true;
}

bool DatabaseManager::CheckExtensionIDs(
    const std::set<std::string>& extension_ids,
    Client* client) {
  return true;
}

bool DatabaseManager::CheckUrlForSubresourceFilter(const GURL& url,
                                                   Client* client) {
  return true;
}

void DatabaseManager::CheckUrlForHighConfidenceAllowlist(
    const GURL& url,
    CheckUrlForHighConfidenceAllowlistCallback callback) {
  ui_task_runner()->PostTask(
      FROM_HERE, base::BindOnce(std::move(callback), false, std::nullopt));
}

void DatabaseManager::MatchDownloadAllowlistUrl(
    const GURL& url,
    base::OnceCallback<void(bool)> callback) {
  ui_task_runner()->PostTask(FROM_HERE,
                             base::BindOnce(std::move(callback), false));
}

safe_browsing::ThreatSource DatabaseManager::GetBrowseUrlThreatSource(
    safe_browsing::CheckBrowseUrlType check_type) const {
  return safe_browsing::ThreatSource::LOCAL_PVER4;
}

safe_browsing::ThreatSource DatabaseManager::GetNonBrowseUrlThreatSource()
    const {
  return safe_browsing::ThreatSource::LOCAL_PVER4;
}

}  // namespace drystone

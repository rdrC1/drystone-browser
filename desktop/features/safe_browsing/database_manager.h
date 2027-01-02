// Copyright 2027 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef DRYSTONE_DESKTOP_SAFE_BROWSING_DATABASE_MANAGER_H_
#define DRYSTONE_DESKTOP_SAFE_BROWSING_DATABASE_MANAGER_H_

#include <array>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>

#include "base/files/file_path.h"
#include "base/memory/raw_ptr.h"
#include "base/memory/weak_ptr.h"
#include "base/time/time.h"
#include "base/timer/timer.h"
#include "components/safe_browsing/core/browser/db/database_manager.h"

namespace network {
class SharedURLLoaderFactory;
class SimpleURLLoader;
}  // namespace network

namespace drystone {

class DangerList;

// Tells Chromium which pages are dangerous, from the lists that the project
// publishes. The lookup happens on the computer and no address leaves it. This
// takes the place of Google's Safe Browsing, so that Chromium's own warning page
// and its settings switch work as usual.
//
// The phone app does the same in Java (safe_browsing/java). Lives on the UI
// thread; files are read and written elsewhere.
class DatabaseManager : public safe_browsing::SafeBrowsingDatabaseManager {
 public:
  DatabaseManager(scoped_refptr<base::SequencedTaskRunner> ui_task_runner,
                  const base::FilePath& folder);

  // safe_browsing::SafeBrowsingDatabaseManager:
  void CancelCheck(Client* client) override;
  bool CanCheckUrl(const GURL& url) const override;
  bool CheckBrowseUrl(const GURL& url,
                      const safe_browsing::SBThreatTypeSet& threat_types,
                      Client* client,
                      safe_browsing::CheckBrowseUrlType check_type) override;
  bool CheckNotificationAbuseUrl(const GURL& url, Client* client) override;
  bool CancelNotificationAbuseCheck(Client* client) override;
  safe_browsing::AsyncMatch CheckCsdAllowlistUrl(const GURL& url,
                                                 Client* client) override;
  bool CheckDownloadUrl(const std::vector<GURL>& url_chain,
                        Client* client) override;
  bool CheckExtensionIDs(const std::set<std::string>& extension_ids,
                         Client* client) override;
  bool CheckUrlForSubresourceFilter(const GURL& url, Client* client) override;
  void CheckUrlForHighConfidenceAllowlist(
      const GURL& url,
      CheckUrlForHighConfidenceAllowlistCallback callback) override;
  void MatchDownloadAllowlistUrl(
      const GURL& url,
      base::OnceCallback<void(bool)> callback) override;
  safe_browsing::ThreatSource GetBrowseUrlThreatSource(
      safe_browsing::CheckBrowseUrlType check_type) const override;
  safe_browsing::ThreatSource GetNonBrowseUrlThreatSource() const override;
  void StartOnUIThread(
      scoped_refptr<network::SharedURLLoaderFactory> url_loader_factory,
      const safe_browsing::SBProtocolConfig& config) override;
  void StopOnUIThread(bool shutdown) override;
  bool IsDatabaseReady() const override;

 private:
  // The large list with everything, and the small one with the newest sites.
  static constexpr size_t kFiles = 2;

  struct File {
    File();
    ~File();

    std::unique_ptr<DangerList> list;
    std::string etag;
    base::TimeTicks checked;
    std::unique_ptr<network::SimpleURLLoader> loader;
  };

  struct Loaded;

  ~DatabaseManager() override;

  void OnLoaded(std::vector<Loaded> loaded);
  void CheckForNewLists();
  void Download(size_t index);
  void OnDownloaded(size_t index, base::FilePath downloaded);
  void OnUnpacked(size_t index,
                  std::string etag,
                  std::unique_ptr<DangerList> list);
  bool IsListed(const GURL& url) const;
  // Answers the checks that wait: for the lists to be read from disk, or for
  // CheckBrowseUrl() to return.
  void AnswerWaiting();

  const base::FilePath folder_;
  std::array<File, kFiles> files_;
  std::map<raw_ptr<Client>, GURL> pending_;
  scoped_refptr<network::SharedURLLoaderFactory> url_loader_factory_;
  base::RepeatingTimer timer_;
  bool loading_ = false;

  base::WeakPtrFactory<DatabaseManager> weak_factory_{this};
};

}  // namespace drystone

#endif  // DRYSTONE_DESKTOP_SAFE_BROWSING_DATABASE_MANAGER_H_

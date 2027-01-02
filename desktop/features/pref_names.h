// Copyright 2027 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

// Settings that only the PC builds have. They are here and not in Chromium's
// pref_names.h, which so much includes that a change rebuilds half the browser.

#ifndef DRYSTONE_DESKTOP_PREF_NAMES_H_
#define DRYSTONE_DESKTOP_PREF_NAMES_H_

namespace drystone {

// Whether light websites are darkened while the browser is dark.
inline constexpr char kDarkenWebsitesPref[] = "drystone.darken_websites";

}  // namespace drystone

#endif  // DRYSTONE_DESKTOP_PREF_NAMES_H_

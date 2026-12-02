// Page store, rotation and drawing for the 32x8 matrix.
// Called from the actions and the display lambda in ulanzi.yaml.
#pragma once
#include "esphome.h"
#include <array>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

namespace ulanzi {

using esphome::Color;

static const char *const TAG = "ulanzi";
static const size_t MAX_PAGES = 16;  // matches MAX_PAGES in ulanzi_pages/app.py
static const size_t MAX_ICONS = 32;
static const int W = 32, H = 8;
static const int ICON_W = 9;  // 8 px icon + 1 px gap

struct Page {
  std::string id, text, icon;
  Color color;
  uint32_t ms;
};
using Icon = std::array<Color, 64>;

struct State {
  std::vector<Page> pages;
  std::map<std::string, Icon> icons;
  Page note;
  bool note_on = false;
  uint32_t note_started = 0;
  int current = -1;  // -1 is the clock
  uint32_t started = 0;
  bool synced = false;  // false until the add-on has sent the page list
  bool show_clock = true;
};

inline State &st() {
  static State s;
  return s;
}

inline Color parse_color(const std::string &s) {
  const char *p = s.c_str();
  if (*p == '#')
    p++;
  char *end;
  uint32_t v = strtoul(p, &end, 16);
  if (strlen(p) != 6 || *end)
    return Color(255, 255, 255);
  return Color((v >> 16) & 255, (v >> 8) & 255, v & 255);
}

inline uint32_t to_ms(int seconds, int fallback) { return (seconds > 0 ? seconds : fallback) * 1000u; }

inline void go(int index) {
  st().current = index;
  st().started = esphome::millis();
}

inline bool visible(int i) {
  auto &s = st();
  if (i < 0)
    return s.show_clock;
  return i < (int) s.pages.size() && !s.pages[i].text.empty();
}

// Move to the next (dir=1) or previous (dir=-1) slot that has something to show.
inline void step(int dir) {
  auto &s = st();
  int n = s.pages.size() + 1;  // +1: the clock
  for (int k = 1; k <= n; k++) {
    int i = (((s.current + 1 + dir * k) % n) + n) % n - 1;
    if (visible(i)) {
      go(i);
      return;
    }
  }
  go(-1);  // nothing to show: the clock, even if switched off
}

// hex: 8x8 pixels, row by row, RRGGBB each = 384 characters
inline void set_icon(const std::string &id, const std::string &hex) {
  auto &s = st();
  if (hex.size() != 384 || hex.find_first_not_of("0123456789abcdefABCDEF") != std::string::npos) {
    ESP_LOGW(TAG, "icon %s: expected 384 hex characters, got %u", id.c_str(), (unsigned) hex.size());
    return;
  }
  if (!s.icons.count(id) && s.icons.size() >= MAX_ICONS) {
    ESP_LOGW(TAG, "icon %s dropped: %u icons is the limit", id.c_str(), (unsigned) MAX_ICONS);
    return;
  }
  Icon &icon = s.icons[id];
  for (int i = 0; i < 64; i++)
    icon[i] = parse_color(hex.substr(i * 6, 6));
}

inline void set_page(const std::string &id, const std::string &text, const std::string &icon,
                     const std::string &color, int seconds) {
  auto &s = st();
  s.synced = true;
  Page p{id, text, icon, parse_color(color), to_ms(seconds, 5)};
  for (auto &old : s.pages) {
    if (old.id == id) {
      old = p;  // keeps the slot and the running timer, so value updates do not restart a scroll
      return;
    }
  }
  if (s.pages.size() >= MAX_PAGES) {
    ESP_LOGW(TAG, "page %s dropped: %u pages is the limit", id.c_str(), (unsigned) MAX_PAGES);
    return;
  }
  s.pages.push_back(p);
}

inline void remove_page(const std::string &id) {
  auto &s = st();
  for (size_t i = 0; i < s.pages.size(); i++) {
    if (s.pages[i].id == id) {
      s.pages.erase(s.pages.begin() + i);
      go(-1);
      return;
    }
  }
}

inline void clear() {
  auto &s = st();
  s.synced = true;
  s.pages.clear();
  s.icons.clear();
  go(-1);
}

inline void show(const std::string &id) {
  auto &s = st();
  for (size_t i = 0; i < s.pages.size(); i++) {
    if (s.pages[i].id == id)
      go(i);
  }
}

inline void notify(const std::string &text, const std::string &icon, const std::string &color, int seconds) {
  auto &s = st();
  s.note = Page{"", text, icon, parse_color(color), to_ms(seconds, 8)};
  s.note_on = true;
  s.note_started = esphome::millis();
}

inline void dismiss() {
  st().note_on = false;
  st().started = esphome::millis();
}

// Draws one page. Returns true once it has been shown long enough:
// its seconds if the text fits, one full pass if it has to scroll.
inline bool draw_page(esphome::display::Display &it, esphome::display::BaseFont *font, const Page &p,
                      uint32_t elapsed, int scroll_ms, int text_y) {
  auto &s = st();
  auto icon = s.icons.find(p.icon);
  int x0 = icon != s.icons.end() ? ICON_W : 0, avail = W - x0;
  int x1, y1, w, h;
  it.get_text_bounds(0, 0, p.text.c_str(), font, esphome::display::TextAlign::TOP_LEFT, &x1, &y1, &w, &h);
  bool done;
  if (w <= avail) {
    it.print(x0 + (avail - w + 1) / 2, text_y, font, p.color, p.text.c_str());
    done = elapsed >= p.ms;
  } else {
    int offset = elapsed / scroll_ms;  // enters at the right edge, leaves under the icon
    it.print(W - offset, text_y, font, p.color, p.text.c_str());
    done = offset >= avail + w;
  }
  if (x0) {
    it.filled_rectangle(0, 0, x0, H, Color(0, 0, 0));
    for (int i = 0; i < 64; i++)
      it.draw_pixel_at(i % 8, i / 8, icon->second[i]);
  }
  return done;
}

inline void draw(esphome::display::Display &it, esphome::display::BaseFont *font, esphome::ESPTime now,
                 bool show_clock, const char *clock_format, int clock_seconds, int scroll_ms, int text_y) {
  auto &s = st();
  s.show_clock = show_clock;
  uint32_t ms = esphome::millis();
  if (s.note_on) {
    if (draw_page(it, font, s.note, ms - s.note_started, scroll_ms, text_y))
      dismiss();
    return;
  }
  if (!visible(s.current))
    step(1);
  bool done;
  if (s.current < 0) {
    Page clock{"", now.is_valid() ? now.strftime(clock_format) : "--:--", "", Color(255, 255, 255),
               to_ms(clock_seconds, 5)};
    done = draw_page(it, font, clock, ms - s.started, scroll_ms, text_y);
  } else {
    done = draw_page(it, font, s.pages[s.current], ms - s.started, scroll_ms, text_y);
  }
  if (done)
    step(1);
}

}  // namespace ulanzi

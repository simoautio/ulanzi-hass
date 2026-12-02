// Page store, rotation and drawing for the 32x8 matrix.
// Called from the actions and the display lambda in ulanzi.yaml.
#pragma once
#include "esphome.h"
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

namespace ulanzi {

using esphome::Color;

static const char *const TAG = "ulanzi";
static const size_t MAX_PAGES = 16;    // matches MAX_PAGES in ulanzi_pages/app.py
static const size_t MAX_ICONS = 64;
static const size_t MAX_FRAMES = 200;  // all icons together, 192 bytes each
static const size_t FRAME_BYTES = 8 * 8 * 3;
static const int W = 32, H = 8;
static const int ICON_W = 9;  // 8 px icon + 1 px gap

struct Page {
  std::string id, text, icon;
  Color color;
  uint32_t ms;
  int bar = -1;       // 0..100 draws a progress bar on the bottom row, -1 none
  std::string graph;  // one character '0'..'8' per column: bar heights, oldest first
  std::string effect; // "", "rainbow", "blink" or "fade"
};

struct Indicator {
  bool on = false, blink = false;
  Color color;
};

// Set from ulanzi.yaml on every frame.
struct Options {
  bool display_on, show_clock, weekday_bar;
  const char *clock_format;
  int clock_seconds, scroll_ms, text_y, transition_ms;
};

struct Icon {
  std::vector<uint8_t> rgb;  // frames of 8x8 RGB
  uint32_t frame_ms = 0;     // 0: still image
};

struct State {
  std::vector<Page> pages;
  std::map<std::string, Icon> icons;
  size_t frames = 0;
  Indicator indicators[3];
  Page note;
  bool note_on = false, note_hold = false;
  uint32_t note_started = 0;
  int current = -1;  // -1 is the clock
  uint32_t started = 0;
  int prev = -1;  // what was showing before, for the slide between pages
  uint32_t prev_elapsed = 0;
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
  auto &s = st();
  uint32_t ms = esphome::millis();
  s.prev = s.current;
  s.prev_elapsed = ms - s.started;
  s.current = index;
  s.started = ms;
}

inline bool visible(int i) {
  auto &s = st();
  if (i < 0)
    return s.show_clock;
  return i < (int) s.pages.size() && (!s.pages[i].text.empty() || !s.pages[i].graph.empty());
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

// hex: one or more 8x8 frames, row by row, RRGGBB per pixel = 384 characters per frame.
// append adds the frames to an icon that exists, so long animations can come in pieces.
inline void set_icon(const std::string &id, const std::string &hex, int frame_ms, bool append) {
  auto &s = st();
  size_t n = hex.size() / (FRAME_BYTES * 2);
  if (n == 0 || hex.size() % (FRAME_BYTES * 2) || hex.find_first_not_of("0123456789abcdefABCDEF") != std::string::npos) {
    ESP_LOGW(TAG, "icon %s: expected a multiple of 384 hex characters, got %u", id.c_str(), (unsigned) hex.size());
    return;
  }
  auto it = s.icons.find(id);
  if (append && it == s.icons.end())
    return;
  if (it != s.icons.end() && !append) {
    s.frames -= it->second.rgb.size() / FRAME_BYTES;
    it->second.rgb.clear();
  }
  if ((it == s.icons.end() && s.icons.size() >= MAX_ICONS) || s.frames + n > MAX_FRAMES) {
    ESP_LOGW(TAG, "icon %s dropped: icon memory is full", id.c_str());
    return;
  }
  Icon &icon = s.icons[id];
  if (!append)
    icon.frame_ms = frame_ms > 0 ? frame_ms : 0;
  for (size_t i = 0; i < hex.size(); i += 2)
    icon.rgb.push_back(strtoul(hex.substr(i, 2).c_str(), nullptr, 16));
  s.frames += n;
}

inline void set_page(const std::string &id, const std::string &text, const std::string &icon,
                     const std::string &color, int seconds, int bar, const std::string &graph,
                     const std::string &effect) {
  auto &s = st();
  s.synced = true;
  Page p{id, text, icon, parse_color(color), to_ms(seconds, 5), bar > 100 ? 100 : bar, graph, effect};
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
      s.prev = -1;
      return;
    }
  }
}

inline void clear() {
  auto &s = st();
  s.synced = true;
  s.pages.clear();
  s.icons.clear();
  s.frames = 0;
  go(-1);
  s.prev = -1;
}

inline void show(const std::string &id) {
  auto &s = st();
  for (size_t i = 0; i < s.pages.size(); i++) {
    if (s.pages[i].id == id)
      go(i);
  }
}

inline void notify(const std::string &text, const std::string &icon, const std::string &color, int seconds,
                   const std::string &effect, bool hold) {
  auto &s = st();
  s.note = Page{"", text, icon, parse_color(color), to_ms(seconds, 8), -1, "", effect};
  s.note_on = true;
  s.note_hold = hold;
  s.note_started = esphome::millis();
}

inline void dismiss() {
  auto &s = st();
  s.note_on = false;
  s.started = esphome::millis();
  s.prev = s.current;  // no slide after a message
}

// index 1..3: top right, middle right, bottom right. An empty colour or "off" switches it off.
inline void set_indicator(int index, const std::string &color, bool blink) {
  if (index < 1 || index > 3)
    return;
  Indicator &ind = st().indicators[index - 1];
  ind.on = !color.empty() && color != "off";
  ind.color = parse_color(color);
  ind.blink = blink;
}

inline Color dim(Color c, float f) { return Color(c.r * f, c.g * f, c.b * f); }

inline Color hue(float h) {
  float r, g, b;
  esphome::hsv_to_rgb((int) h % 360, 1.0f, 1.0f, r, g, b);
  return Color(r * 255, g * 255, b * 255);
}

inline int text_width(esphome::display::Display &it, esphome::display::BaseFont *font, const char *text) {
  int x1, y1, w, h;
  it.get_text_bounds(0, 0, text, font, esphome::display::TextAlign::TOP_LEFT, &x1, &y1, &w, &h);
  return w;
}

inline void print_text(esphome::display::Display &it, esphome::display::BaseFont *font, int x, int y,
                       const Page &p, uint32_t elapsed) {
  if (p.effect == "blink" && (elapsed / 500) % 2)
    return;
  if (p.effect == "fade") {
    float phase = (elapsed % 2000) / 1000.0f;  // 0..2
    it.print(x, y, font, dim(p.color, 0.15f + 0.85f * (phase < 1 ? 1 - phase : phase - 1)), p.text.c_str());
    return;
  }
  if (p.effect != "rainbow") {
    it.print(x, y, font, p.color, p.text.c_str());
    return;
  }
  const char *t = p.text.c_str();
  for (int n = 0; *t; n++) {  // one UTF-8 character at a time, each its own colour
    int len = 1;
    while ((t[len] & 0xC0) == 0x80)
      len++;
    std::string ch(t, len);
    it.print(x, y, font, hue(elapsed / 8.0f + n * 30), ch.c_str());
    x += text_width(it, font, ch.c_str());
    t += len;
  }
}

// Draws one page, shifted down by dy rows. Returns true once it has been shown long enough:
// its seconds if everything fits, one full pass if the text has to scroll.
// The add-on's preview (ulanzi_pages/index.html, drawPage) mirrors this; change both.
inline bool draw_page(esphome::display::Display &it, esphome::display::BaseFont *font, const Page &p,
                      uint32_t elapsed, const Options &o, int dy = 0) {
  auto &s = st();
  auto icon = s.icons.find(p.icon);
  bool has_icon = icon != s.icons.end() && !icon->second.rgb.empty();
  int x0 = has_icon ? ICON_W : 0, avail = W - x0;
  bool done = elapsed >= p.ms;

  if (!p.graph.empty()) {
    int n = p.graph.size(), skip = n > avail ? n - avail : 0;  // too many columns: keep the newest
    for (int i = skip; i < n; i++) {
      int h = p.graph[i] - '0', x = W - (n - i);
      if (h > 0 && h <= H)
        it.filled_rectangle(x, H - h + dy, 1, h, p.color);
    }
  } else {
    int w = text_width(it, font, p.text.c_str());
    int y = (p.bar >= 0 ? o.text_y - 1 : o.text_y) + dy;  // a bar takes the bottom row
    if (w <= avail) {
      print_text(it, font, x0 + (avail - w + 1) / 2, y, p, elapsed);
    } else {
      int offset = elapsed / o.scroll_ms;  // enters at the right edge, leaves under the icon
      print_text(it, font, W - offset, y, p, elapsed);
      done = offset >= avail + w;
    }
    if (p.bar >= 0) {
      int lit = (avail * p.bar + 50) / 100;
      it.filled_rectangle(x0, H - 1 + dy, avail, 1, Color(40, 40, 40));
      if (lit > 0)
        it.filled_rectangle(x0, H - 1 + dy, lit, 1, p.color);
    }
  }

  if (has_icon) {
    const Icon &ic = icon->second;
    size_t frames = ic.rgb.size() / FRAME_BYTES;
    size_t frame = ic.frame_ms ? (elapsed / ic.frame_ms) % frames : 0;
    const uint8_t *px = &ic.rgb[frame * FRAME_BYTES];
    it.filled_rectangle(0, dy, x0, H, Color(0, 0, 0));
    for (int i = 0; i < 64; i++)
      it.draw_pixel_at(i % 8, i / 8 + dy, Color(px[i * 3], px[i * 3 + 1], px[i * 3 + 2]));
  }
  return done;
}

// Slot -1 is the clock, the others are pages.
inline bool draw_slot(esphome::display::Display &it, esphome::display::BaseFont *font, esphome::ESPTime now,
                      int index, uint32_t elapsed, const Options &o, int dy) {
  auto &s = st();
  if (index >= 0)
    return index < (int) s.pages.size() ? draw_page(it, font, s.pages[index], elapsed, o, dy) : true;
  Page clock{"", now.is_valid() ? now.strftime(o.clock_format) : "--:--", "", Color(255, 255, 255),
             to_ms(o.clock_seconds, 5)};
  if (!o.weekday_bar)
    return draw_page(it, font, clock, elapsed, o, dy);
  bool done = draw_page(it, font, clock, elapsed, o, dy - 1);
  int today = now.is_valid() ? (now.day_of_week + 5) % 7 : -1;  // Monday first
  for (int d = 0; d < 7; d++)
    it.filled_rectangle(2 + d * 4, H - 1 + dy, 3, 1, d == today ? Color(255, 255, 255) : Color(50, 50, 50));
  return done;
}

inline void draw(esphome::display::Display &it, esphome::display::BaseFont *font, esphome::ESPTime now,
                 const Options &o) {
  auto &s = st();
  s.show_clock = o.show_clock;
  if (!o.display_on)
    return;
  uint32_t ms = esphome::millis();
  if (s.note_on) {
    if (draw_page(it, font, s.note, ms - s.note_started, o)) {
      if (s.note_hold)
        s.note_started = ms;  // stays, and scrolls again, until the middle button
      else
        dismiss();
    }
  } else {
    if (!visible(s.current))
      step(1);
    uint32_t elapsed = ms - s.started, slide = o.transition_ms;
    if (elapsed < slide && s.prev != s.current) {  // old page slides out at the top, new one in from below
      int shift = elapsed * H / slide;
      draw_slot(it, font, now, s.prev, s.prev_elapsed, o, -shift);
      draw_slot(it, font, now, s.current, 0, o, H - shift);
    } else if (draw_slot(it, font, now, s.current, elapsed - (s.prev != s.current ? slide : 0), o, 0)) {
      step(1);
    }
  }
  static const int8_t DOTS[3][3][2] = {{{31, 0}, {30, 0}, {31, 1}}, {{31, 3}, {31, 4}, {31, 4}}, {{31, 7}, {30, 7}, {31, 6}}};
  for (int i = 0; i < 3; i++) {
    const Indicator &ind = s.indicators[i];
    if (ind.on && !(ind.blink && (ms / 500) % 2)) {
      for (auto &d : DOTS[i])
        it.draw_pixel_at(d[0], d[1], ind.color);
    }
  }
}

}  // namespace ulanzi

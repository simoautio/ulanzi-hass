// Page store, rotation and drawing for the 32x8 matrix.
// Called from the actions and the display lambda in ulanzi.yaml.
//
// Every frame is drawn into an off-screen Canvas first. That makes transitions
// (two pages blended), overlays and software dimming possible.
//
// The rotation is a list of slots: first the clock's own pages (clock, date,
// temperature, humidity, battery), then the pages Home Assistant sent.
#pragma once
#include "esphome.h"
#include "icons.h"
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <string>
#include <vector>

namespace ulanzi {

using esphome::Color;

static const char *const TAG = "ulanzi";
static const size_t MAX_PAGES = 16;    // matches MAX_PAGES in ulanzi_pages/app.py
static const size_t MAX_ICONS = 64;
static const size_t MAX_FRAMES = 200;  // all icons together, 192 bytes each
static const size_t MAX_NOTES = 8;     // messages waiting their turn
static const size_t FRAME_BYTES = 8 * 8 * 3;
static const int W = 32, H = 8;
static const int ICON_W = 9;  // 8 px icon + 1 px gap
static const uint32_t HOLD_MS = 1000;  // long text rests this long before it starts to move
static const int LOOP_GAP = 8;         // px between the end of the text and its next copy
static const Color BLACK(0, 0, 0);
static const Color WHITE(255, 255, 255);

enum Builtin { B_CLOCK, B_DATE, B_TEMP, B_HUM, B_BATT, B_COUNT };
enum Face { F_TIME, F_CALENDAR, F_RINGS, F_BIG, F_BINARY };
// Order matches the "Transition" select in ulanzi.yaml.
enum Transition { T_NONE, T_SLIDE, T_ROLL, T_FADE, T_DIM, T_WIPE, T_CURTAIN, T_SPLIT, T_BLINDS, T_DISSOLVE, T_BLOCKS,
                  T_RIPPLE, T_DIAMOND, T_RAIN, T_FLASH, T_RANDOM };

class Canvas final : public esphome::display::Display {
 public:
  Color px[W * H];
  void wipe(Color c = BLACK) {
    for (auto &p : px)
      p = c;
  }
  void draw_pixel_at(int x, int y, Color color) override {
    if (x >= 0 && x < W && y >= 0 && y < H)
      px[y * W + x] = color;
  }
  esphome::display::DisplayType get_display_type() override { return esphome::display::DISPLAY_TYPE_COLOR; }
  void update() override {}

 protected:
  int get_width_internal() override { return W; }
  int get_height_internal() override { return H; }
};

struct Seg {  // a run of text, with its own colour if [#rrggbb] came before it
  std::string text;
  bool own;
  Color color;
};

struct Cmd {  // one drawing command, see parse_draw
  char type;
  int a[4];
  Color color;
  std::string text;
};

struct Page {
  std::string id, text, icon;
  Color color = WHITE;
  uint32_t ms = 5000;
  int bar = -1;       // 0..100 draws a progress bar on the bottom row, -1 none
  std::string graph;  // one character '0'..'8' per column: heights, oldest first
  std::string effect; // text effect: "", "rainbow", "blink" or "fade"
  // from the options string
  std::vector<Seg> segs;
  std::vector<Cmd> draw;
  std::string overlay, fx;  // weather overlay, animated background
  std::string scroll;       // how long text moves: "" (once through), "loop" or "bounce"
  char align = 'c';         // text that fits: l, c or r
  Color bg = BLACK, grad = BLACK;
  bool has_grad = false, line = false, push = false;
  // messages only
  bool hold = false, wakeup = false;
  std::string name;  // lets this one message be dismissed wherever it is in the queue
};

struct Icon {
  std::vector<uint8_t> rgb;  // frames of 8x8 RGB
  uint32_t frame_ms = 0;     // 0: still image
};

struct Indicator {
  bool on = false, blink = false, fade = false;
  Color color;
};

// Set from ulanzi.yaml on every frame.
struct Options {
  bool display_on;
  bool show[B_COUNT];  // which of the clock's own pages are in the rotation
  int face;            // Face
  bool weekday_bar, colon_blink, clock_only;
  const char *clock_format, *date_format;
  float temperature, humidity, battery;  // NAN when unknown
  int builtin_seconds, scroll_ms, text_y;
  int transition_ms, transition;
  const char *overlay;  // shown on every page that has none of its own
  float dim;            // 0..1, software dimming on top of the brightness (night mode)
  bool monday_first;
  bool wifi_down, ha_down;  // small warning pixels on the left edge
};

struct State {
  std::vector<Page> pages;
  std::map<std::string, Icon> icons;
  size_t frames = 0;
  Indicator indicators[3];
  std::deque<Page> notes;  // front is showing
  uint32_t note_started = 0;
  int current = 0;  // slot: 0..B_COUNT-1 the clock's own pages, then pages
  uint32_t started = 0;
  int prev = 0;  // what was showing before, for the transition
  uint32_t prev_elapsed = 0;
  int transition = T_NONE;  // the one in use for the running change, -1: not picked yet
  bool paused = false;      // stay on this page
  bool synced = false;      // false until the add-on has sent the page list
  bool show[B_COUNT] = {true, false, false, false, false};
  bool mood = false;  // mood light: the whole panel in one colour
  Color mood_color;
};

inline State &st() {
  static State s;
  return s;
}

// ---------- small helpers ----------

inline bool parse_hex(const char *p, Color &out) {
  if (*p == '#')
    p++;
  char *end;
  uint32_t v = strtoul(p, &end, 16);
  if (end - p != 6)
    return false;
  out = Color((v >> 16) & 255, (v >> 8) & 255, v & 255);
  return true;
}

inline Color parse_color(const std::string &s) {
  Color c = WHITE;
  if (s.size() == 7 || s.size() == 6)
    parse_hex(s.c_str(), c);
  return c;
}

inline uint32_t to_ms(int seconds, int fallback) { return (seconds > 0 ? seconds : fallback) * 1000u; }
inline Color dim(Color c, float f) { return Color(c.r * f, c.g * f, c.b * f); }
inline Color mix(Color a, Color b, float t) {
  return Color(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t);
}
inline Color hue(float h, float level = 1) {
  float r, g, b;
  h = fmodf(h, 360);
  esphome::hsv_to_rgb(h < 0 ? h + 360 : h, 1.0f, 1.0f, r, g, b);
  return Color(r * 255 * level, g * 255 * level, b * 255 * level);
}
inline float frand() { return (esphome::random_uint32() & 0xFFFF) / 65535.0f; }
inline uint32_t hash(uint32_t i) {  // mirrored in index.html
  i = (i ^ 61) ^ (i >> 16);
  i *= 9;
  i ^= i >> 4;
  i *= 0x27d4eb2d;
  return i ^ (i >> 15);
}

inline std::vector<std::string> split(const std::string &s, char sep) {
  std::vector<std::string> out;
  size_t start = 0;
  for (;;) {
    size_t end = s.find(sep, start);
    out.push_back(s.substr(start, end == std::string::npos ? end : end - start));
    if (end == std::string::npos)
      return out;
    start = end + 1;
  }
}

// "Normal [#ff0000]red[#] normal" -> runs of text. Also keeps the text without the markers.
inline void parse_text(const std::string &raw, Page &p) {
  p.segs.clear();
  p.text.clear();
  Seg seg{"", false, BLACK};
  for (size_t i = 0; i < raw.size();) {
    Color c;
    bool colour = raw.compare(i, 2, "[#") == 0 && i + 9 <= raw.size() && raw[i + 8] == ']' && parse_hex(&raw[i + 2], c);
    bool reset = raw.compare(i, 3, "[#]") == 0;
    if (colour || reset) {
      if (!seg.text.empty())
        p.segs.push_back(seg);
      seg = Seg{"", colour, c};
      i += colour ? 9 : 3;
    } else {
      seg.text += raw[i];
      p.text += raw[i++];
    }
  }
  if (!seg.text.empty())
    p.segs.push_back(seg);
}

// Drawing commands, separated by ';'. Colours are #rrggbb.
//   p,x,y,colour            pixel
//   l,x0,y0,x1,y1,colour    line
//   r,x,y,w,h,colour        rectangle outline      f,x,y,w,h,colour   filled rectangle
//   c,x,y,radius,colour     circle outline         d,x,y,radius,colour  filled circle (disc)
//   t,x,y,text,colour       text (no ',' or ';' in it)
//   b,x,y,w,h,hex           picture: w*h pixels row by row, RRGGBB each; black is see-through
inline void parse_draw(const std::string &spec, Page &p) {
  p.draw.clear();
  if (spec.empty())
    return;
  for (auto &part : split(spec, ';')) {
    auto f = split(part, ',');
    if (f.size() < 4 || f[0].size() != 1 || p.draw.size() >= 24)
      continue;
    Cmd cmd{f[0][0], {0, 0, 0, 0}, parse_color(f.back()), ""};
    size_t numbers = f.size() - 2;
    if (cmd.type == 't') {
      cmd.text = f[3];
      numbers = 2;
    }
    if (cmd.type == 'b') {  // keep the pixels as bytes
      const std::string &hex = f.back();
      if (f.size() != 6 || hex.size() != (size_t) atoi(f[3].c_str()) * atoi(f[4].c_str()) * 6 || hex.size() > W * H * 6)
        continue;
      for (size_t i = 0; i < hex.size(); i += 2)
        cmd.text += (char) strtoul(hex.substr(i, 2).c_str(), nullptr, 16);
    }
    for (size_t i = 0; i < numbers && i < 4; i++)
      cmd.a[i] = atoi(f[i + 1].c_str());
    p.draw.push_back(cmd);
  }
}

// "overlay=snow|fx=plasma|bg=#000020|grad=#00ff00|line=1|push=1|scroll=loop|align=l"
inline void parse_options(const std::string &options, Page &p) {
  if (options.empty())
    return;
  for (auto &part : split(options, '|')) {
    size_t eq = part.find('=');
    if (eq == std::string::npos)
      continue;
    std::string k = part.substr(0, eq), v = part.substr(eq + 1);
    if (k == "overlay")
      p.overlay = v;
    else if (k == "fx")
      p.fx = v;
    else if (k == "bg")
      p.bg = parse_color(v);
    else if (k == "grad") {
      p.grad = parse_color(v);
      p.has_grad = true;
    } else if (k == "line")
      p.line = v == "1";
    else if (k == "push")
      p.push = v == "1";
    else if (k == "scroll")
      p.scroll = v;
    else if (k == "align" && !v.empty())
      p.align = v[0];
  }
}

inline Page make_page(const std::string &id, const std::string &text, const std::string &icon,
                      const std::string &color, uint32_t ms, int bar, const std::string &graph,
                      const std::string &effect, const std::string &options, const std::string &draw) {
  Page p;
  p.id = id;
  p.icon = icon;
  p.color = parse_color(color);
  p.ms = ms;
  p.bar = bar > 100 ? 100 : bar;
  p.graph = graph;
  p.effect = effect;
  parse_text(text, p);
  parse_options(options, p);
  parse_draw(draw, p);
  return p;
}

// ---------- rotation ----------

inline void go(int slot, bool animate = true) {
  auto &s = st();
  uint32_t ms = esphome::millis();
  s.prev = animate ? s.current : slot;
  s.prev_elapsed = ms - s.started;
  s.current = slot;
  s.started = ms;
  s.transition = -1;  // picked when it is first drawn
}

inline bool visible(int slot) {
  auto &s = st();
  if (slot < B_COUNT)
    return slot >= 0 && s.show[slot];
  if (slot - B_COUNT >= (int) s.pages.size())
    return false;
  const Page &p = s.pages[slot - B_COUNT];
  return !p.text.empty() || !p.graph.empty() || !p.draw.empty();
}

// Move to the next (dir=1) or previous (dir=-1) slot that has something to show.
inline void step(int dir) {
  auto &s = st();
  int n = B_COUNT + s.pages.size();
  for (int k = 1; k <= n; k++) {
    int i = (((s.current + dir * k) % n) + n) % n;
    if (visible(i)) {
      go(i, i != s.current);
      return;
    }
  }
  go(B_CLOCK, false);  // nothing to show: the clock, even if switched off
}

// ---------- actions ----------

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
                     const std::string &effect, const std::string &options, const std::string &draw) {
  auto &s = st();
  s.synced = true;
  Page p = make_page(id, text, icon, color, to_ms(seconds, 5), bar, graph, effect, options, draw);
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
      go(B_CLOCK, false);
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
  go(B_CLOCK, false);
}

inline void show(const std::string &id) {
  auto &s = st();
  static const char *const OWN[B_COUNT] = {"clock", "date", "temperature", "humidity", "battery"};
  for (int i = 0; i < B_COUNT; i++) {
    if (id == OWN[i])
      go(i);
  }
  for (size_t i = 0; i < s.pages.size(); i++) {
    if (s.pages[i].id == id)
      go(B_COUNT + i);
  }
}

// Messages queue up and show in turn. stack=false replaces the one showing instead.
// A held one stays until dismissed. wakeup shows it even while the display is off.
inline void notify(const std::string &text, const std::string &icon, const std::string &color, int seconds,
                   const std::string &effect, bool hold, const std::string &overlay, bool stack, bool wakeup,
                   const std::string &name) {
  auto &s = st();
  Page p = make_page("", text, icon, color, to_ms(seconds, 8), -1, "", effect, "", "");
  p.name = name;
  p.overlay = overlay;
  p.hold = hold;
  p.wakeup = wakeup;
  if (!stack && !s.notes.empty()) {
    s.notes.front() = p;
    s.note_started = esphome::millis();
    return;
  }
  if (s.notes.size() >= MAX_NOTES)
    s.notes.pop_back();
  if (s.notes.empty())
    s.note_started = esphome::millis();
  s.notes.push_back(p);
}

inline void dismiss() {
  auto &s = st();
  if (!s.notes.empty())
    s.notes.pop_front();
  s.note_started = s.started = esphome::millis();
  s.prev = s.current;  // no transition after a message
}

// Removes the messages with this name, showing or waiting. An empty name: the one showing.
inline void dismiss_named(const std::string &name) {
  auto &s = st();
  if (name.empty() || (!s.notes.empty() && s.notes.front().name == name)) {
    dismiss();
    if (name.empty())
      return;
  }
  for (size_t i = s.notes.size(); i-- > 0;) {
    if (s.notes[i].name == name) {
      if (i == 0)
        dismiss();
      else
        s.notes.erase(s.notes.begin() + i);
    }
  }
}

inline void dismiss_all() {
  st().notes.clear();
  dismiss();
}

// Middle button: dismiss a message if one shows, otherwise stay on / leave the current page.
inline void middle_button() {
  auto &s = st();
  if (!s.notes.empty())
    dismiss();
  else
    s.paused = !s.paused;
}

// index 1..3: top right, middle right, bottom right. An empty colour or "off" switches it off.
inline void set_indicator(int index, const std::string &color, bool blink, bool fade) {
  if (index < 1 || index > 3)
    return;
  Indicator &ind = st().indicators[index - 1];
  ind.on = !color.empty() && color != "off";
  ind.color = parse_color(color);
  ind.blink = blink;
  ind.fade = fade;
}

// The whole panel in one colour. An empty colour or "off" ends it.
inline void moodlight(const std::string &color) {
  auto &s = st();
  s.mood = !color.empty() && color != "off";
  s.mood_color = parse_color(color);
}

// True between start and end o'clock, also across midnight (22:00 to 07:00).
inline bool in_hours(esphome::ESPTime now, int start_h, int start_m, int end_h, int end_m) {
  if (!now.is_valid())
    return false;
  int t = now.hour * 60 + now.minute, a = start_h * 60 + start_m, b = end_h * 60 + end_m;
  return a <= b ? (t >= a && t < b) : (t >= a || t < b);
}

// ---------- drawing ----------

inline int text_width(esphome::display::Display &it, esphome::display::BaseFont *font, const char *text) {
  int x1, y1, w, h;
  it.get_text_bounds(0, 0, text, font, esphome::display::TextAlign::TOP_LEFT, &x1, &y1, &w, &h);
  return w;
}

// One character at a time, so each can have its own colour.
inline void print_text(Canvas &it, esphome::display::BaseFont *font, int x, int y, const Page &p, int width,
                       uint32_t elapsed) {
  if (p.effect == "blink" && (elapsed / 500) % 2)
    return;
  float level = 1;
  if (p.effect == "fade") {
    float phase = (elapsed % 2000) / 1000.0f;  // 0..2
    level = 0.15f + 0.85f * (phase < 1 ? 1 - phase : phase - 1);
  }
  int start = x, n = 0;
  for (auto &seg : p.segs) {
    const char *t = seg.text.c_str();
    while (*t) {
      int len = 1;
      while ((t[len] & 0xC0) == 0x80)
        len++;
      std::string ch(t, len);
      Color c = p.color;
      if (p.effect == "rainbow")
        c = hue(elapsed / 8.0f + n * 30);
      else if (seg.own)
        c = seg.color;
      else if (p.has_grad && width > 1)
        c = mix(p.color, p.grad, (float) (x - start) / (width - 1));
      it.print(x, y, font, dim(c, level), ch.c_str());
      x += text_width(it, font, ch.c_str());
      t += len;
      n++;
    }
  }
}

inline void run_draw(Canvas &it, esphome::display::BaseFont *font, const Page &p) {
  for (auto &c : p.draw) {
    switch (c.type) {
      case 'p': it.draw_pixel_at(c.a[0], c.a[1], c.color); break;
      case 'l': it.line(c.a[0], c.a[1], c.a[2], c.a[3], c.color); break;
      case 'r': it.rectangle(c.a[0], c.a[1], c.a[2], c.a[3], c.color); break;
      case 'f': it.filled_rectangle(c.a[0], c.a[1], c.a[2], c.a[3], c.color); break;
      case 'c': it.circle(c.a[0], c.a[1], c.a[2], c.color); break;
      case 'd': it.filled_circle(c.a[0], c.a[1], c.a[2], c.color); break;
      case 't': it.print(c.a[0], c.a[1], font, c.color, c.text.c_str()); break;
      case 'b':
        for (int i = 0; i < c.a[2] * c.a[3]; i++) {
          const uint8_t *px = (const uint8_t *) &c.text[i * 3];
          if (px[0] | px[1] | px[2])
            it.draw_pixel_at(c.a[0] + i % c.a[2], c.a[1] + i / c.a[2], Color(px[0], px[1], px[2]));
        }
        break;
    }
  }
}

// Animated backgrounds. Each is a pure function of position and time, so the
// add-on's preview (index.html, fxColor) can be the same formula. Kept dim so text stays readable.
inline Color fx_color(const std::string &name, int x, int y, uint32_t ms) {
  float T = (ms % 3600000u) / 1000.0f;
  if (name == "plasma") {
    float v = sinf(x * 0.35f + T) + sinf(y * 0.6f + T * 1.3f) + sinf((x + y) * 0.25f + T * 0.7f);
    return hue(v * 60 + T * 40, 0.45f);
  }
  if (name == "waves")
    return hue(x * 10 + T * 60, 0.4f);
  if (name == "checker")
    return ((x / 2 + y / 2 + (int) (T * 2)) & 1) ? hue(T * 30, 0.4f) : hue(T * 30 + 180, 0.25f);
  if (name == "matrix") {
    uint32_t h = hash(x * 7919 + 1);
    float speed = 6 + (h & 7), len = H + 6 + ((h >> 4) & 7);
    float d = fmodf(T * speed + ((h >> 8) & 15), len) - y;
    if (d < 0 || d >= 6)
      return BLACK;
    return d < 1 ? Color(150, 255, 150) : Color(0, 200 * (6 - d) / 6, 0);
  }
  if (name == "stars") {
    uint32_t h = hash(y * W + x);
    if (h & 7)
      return BLACK;
    float v = sinf(6.28318f * (T / (2 + ((h >> 3) & 3)) + ((h >> 8) & 255) / 255.0f));
    return v > 0 ? dim(WHITE, v * v * 0.8f) : BLACK;
  }
  if (name == "ripple") {
    float dx = x - 15.5f, dy = (y - 3.5f) * 2, d = sqrtf(dx * dx + dy * dy);
    return hue(T * 20 + d * 8, (sinf(d * 0.8f - T * 4) + 1) / 2 * 0.45f);
  }
  if (name == "radar") {
    float diff = fmodf(T * 2 - atan2f((y - 3.5f) * 2, x - 15.5f), 6.28318f);
    if (diff < 0)
      diff += 6.28318f;
    float b = 1 - diff / 2.5f;
    return b > 0 ? Color(0, 255 * b * 0.6f, 40 * b) : BLACK;
  }
  return BLACK;
}

inline void draw_background(Canvas &it, const Page &p, uint32_t ms) {
  if (p.fx.empty()) {
    it.wipe(p.bg);
    return;
  }
  for (int i = 0; i < W * H; i++)
    it.px[i] = fx_color(p.fx, i % W, i / W, ms);
}

// Weather-like overlays drawn behind the text.
inline void draw_overlay(Canvas &it, const std::string &name, uint32_t ms) {
  struct Drop {
    float x, y, v;
  };
  static Drop drops[16];
  static uint32_t last = 0, flash_at = 0;
  static bool ready = false;
  if (name.empty() || name == "none")
    return;
  if (!ready) {
    for (auto &d : drops)
      d = Drop{frand() * W, frand() * H, frand()};
    ready = true;
  }
  float dt = (ms - last) / 1000.0f;
  last = ms;
  if (dt > 0.2f)
    dt = 0.2f;

  if (name == "frost") {  // twinkling points
    for (int i = 0; i < 10; i++) {
      Drop &d = drops[i];
      d.v += dt * (0.3f + (i % 4) * 0.12f);
      if (d.v >= 1)
        d = Drop{frand() * W, frand() * H, 0};
      it.draw_pixel_at((int) d.x, (int) d.y, dim(Color(150, 220, 255), sinf(d.v * 3.14159f) * 0.8f));
    }
    return;
  }

  int count = 8;
  float lo = 2.5f, hi = 5.0f, slant = 0;
  Color c(170, 170, 180);
  if (name == "rain") {
    count = 10, lo = 14, hi = 22, c = Color(40, 90, 230);
  } else if (name == "drizzle") {
    count = 5, lo = 7, hi = 11, c = Color(40, 90, 200);
  } else if (name == "storm" || name == "thunder") {
    count = 16, lo = 20, hi = 30, slant = 0.5f, c = Color(40, 90, 230);
  }
  if (name == "thunder") {
    if (ms > flash_at + 400)
      flash_at = ms + 2500 + (uint32_t) (frand() * 5000);
    uint32_t since = ms - flash_at;
    if (ms >= flash_at && (since < 60 || (since > 140 && since < 220)))
      it.wipe(Color(90, 90, 120));
  }
  for (int i = 0; i < count; i++) {
    Drop &d = drops[i];
    float speed = lo + (hi - lo) * d.v;
    d.y += speed * dt;
    d.x += name == "snow" ? sinf(ms / 700.0f + i) * dt * 1.5f : -speed * slant * dt;
    if (d.y >= H)
      d = Drop{frand() * (W + (slant > 0 ? H : 0)), 0, frand()};
    it.draw_pixel_at((int) d.x, (int) d.y, c);
  }
}

inline void draw_icon(Canvas &it, const Icon &ic, int x, uint32_t elapsed, Color bg) {
  size_t frames = ic.rgb.size() / FRAME_BYTES;
  size_t frame = ic.frame_ms ? (elapsed / ic.frame_ms) % frames : 0;
  const uint8_t *px = &ic.rgb[frame * FRAME_BYTES];
  it.filled_rectangle(x, 0, ICON_W, H, bg);
  for (int i = 0; i < 64; i++)
    it.draw_pixel_at(x + i % 8, i / 8, Color(px[i * 3], px[i * 3 + 1], px[i * 3 + 2]));
}

// Seven day marks on one row, today lit.
inline void draw_weekdays(Canvas &it, esphome::ESPTime now, int x, int seg, int y, bool monday_first) {
  int today = !now.is_valid() ? -1 : monday_first ? (now.day_of_week + 5) % 7 : now.day_of_week - 1;
  for (int d = 0; d < 7; d++)
    it.filled_rectangle(x + d * (seg + 1), y, seg, 1, d == today ? WHITE : Color(60, 60, 60));
}

// Where long text is at a moment, and whether it has been shown long enough.
// Text starts readable at the left, rests, then moves. Mirrored by scrollPos in index.html.
struct ScrollPos {
  int x;
  bool done;
};
inline ScrollPos scroll_pos(const Page &p, int w, int x0, int avail, uint32_t elapsed, int scroll_ms, bool pushing) {
  int offset = elapsed > HOLD_MS ? (elapsed - HOLD_MS) / scroll_ms : 0;
  if (p.scroll == "loop") {  // round and round, a copy following behind
    int period = w + LOOP_GAP;
    return {x0 - offset % period, offset >= period && elapsed >= p.ms};
  }
  if (p.scroll == "bounce") {  // to the end and back, resting at each turn
    int range = w - avail;
    uint32_t leg = HOLD_MS + range * scroll_ms, at = elapsed % (2 * leg);
    bool back = at >= leg;
    uint32_t m = back ? at - leg : at;
    int moved = m > HOLD_MS ? std::min(range, (int) ((m - HOLD_MS) / scroll_ms)) : 0;
    return {x0 - (back ? range - moved : moved), elapsed >= 2 * leg && elapsed >= p.ms};
  }
  return {x0 - offset, offset >= (pushing ? w + x0 : w)};  // once through, out at the left
}

// Draws one page. Returns true once it has been shown long enough:
// its seconds if everything fits, one full pass if the text has to scroll.
// The add-on's preview (ulanzi_pages/index.html, drawPage) mirrors this; change both.
inline bool draw_page(Canvas &it, esphome::display::BaseFont *font, const Page &p, uint32_t elapsed,
                      const Options &o) {
  auto &s = st();
  uint32_t ms = esphome::millis();
  draw_background(it, p, ms);
  draw_overlay(it, p.overlay.empty() ? o.overlay : p.overlay, ms);
  run_draw(it, font, p);

  auto icon = s.icons.find(p.icon);
  bool has_icon = icon != s.icons.end() && !icon->second.rgb.empty();
  int x0 = has_icon ? ICON_W : 0, avail = W - x0, icon_x = 0;
  bool done = elapsed >= p.ms;

  if (!p.graph.empty()) {
    int n = p.graph.size(), skip = n > avail ? n - avail : 0;  // too many columns: keep the newest
    for (int i = skip; i < n; i++) {
      int h = p.graph[i] - '0', x = W - (n - i);
      if (h < 1 || h > H)
        continue;
      if (p.line)
        it.draw_pixel_at(x, H - h, p.color);
      else
        it.filled_rectangle(x, H - h, 1, h, p.color);
    }
  } else if (!p.text.empty()) {
    int w = text_width(it, font, p.text.c_str());
    int y = p.bar >= 0 ? o.text_y - 1 : o.text_y;  // a bar takes the bottom row
    if (w <= avail) {
      int x = p.align == 'l' ? x0 : p.align == 'r' ? W - w : x0 + (avail - w + 1) / 2;
      print_text(it, font, x, y, p, w, elapsed);
    } else {
      bool pushing = p.push && has_icon && p.scroll.empty();  // the text pushes the icon out ahead of it
      ScrollPos pos = scroll_pos(p, w, x0, avail, elapsed, o.scroll_ms, pushing);
      print_text(it, font, pos.x, y, p, w, elapsed);
      if (p.scroll == "loop")
        print_text(it, font, pos.x + w + LOOP_GAP, y, p, w, elapsed);
      if (pushing)
        icon_x = pos.x - ICON_W;
      done = pos.done;
    }
  }
  if (p.bar >= 0) {
    int lit = (avail * p.bar + 50) / 100;
    it.filled_rectangle(x0, H - 1, avail, 1, Color(40, 40, 40));
    if (lit > 0)
      it.filled_rectangle(x0, H - 1, lit, 1, p.color);
  }
  if (has_icon && icon_x > -ICON_W)
    draw_icon(it, icon->second, icon_x, elapsed, p.fx.empty() ? p.bg : BLACK);
  return done;
}

// Own digit shapes: 3x5 for the calendar sheet, 5x7 for the big clock. One row per byte, left bit highest.
static const uint8_t DIGITS[10][5] = {{7, 5, 5, 5, 7}, {2, 6, 2, 2, 7}, {7, 1, 7, 4, 7}, {7, 1, 7, 1, 7}, {5, 5, 7, 1, 1},
                                      {7, 4, 7, 1, 7}, {7, 4, 7, 5, 7}, {7, 1, 1, 1, 1}, {7, 5, 7, 5, 7}, {7, 5, 7, 1, 7}};
static const uint8_t BIG[10][7] = {
    {14, 17, 19, 21, 25, 17, 14}, {4, 12, 4, 4, 4, 4, 14},     {14, 17, 1, 2, 4, 8, 31},   {31, 2, 4, 2, 1, 17, 14},
    {2, 6, 10, 18, 31, 2, 2},     {31, 16, 30, 1, 1, 17, 14},  {6, 8, 16, 30, 17, 17, 14}, {31, 1, 2, 4, 8, 8, 8},
    {14, 17, 17, 14, 17, 17, 14}, {14, 17, 17, 15, 1, 2, 12}};

inline void small_digit(Canvas &it, int digit, int x, int y, Color c) {
  for (int row = 0; row < 5; row++)
    for (int col = 0; col < 3; col++)
      if (DIGITS[digit][row] & (4 >> col))
        it.draw_pixel_at(x + col, y + row, c);
}

inline void big_digit(Canvas &it, int digit, int x, Color c) {
  for (int row = 0; row < 7; row++)
    for (int col = 0; col < 5; col++)
      if (BIG[digit][row] & (16 >> col))
        it.draw_pixel_at(x + col, row, c);
}

// The clock, in one of five faces.
inline bool draw_clock(Canvas &it, esphome::display::BaseFont *font, esphome::ESPTime now, uint32_t elapsed,
                       const Options &o) {
  it.wipe();
  draw_overlay(it, o.overlay, esphome::millis());
  bool done = elapsed >= to_ms(o.builtin_seconds, 8);
  bool valid = now.is_valid(), colon_on = !o.colon_blink || now.second % 2 == 0;

  if (o.face == F_BIG && valid) {  // HH:MM filling the panel
    static const int8_t X[4] = {2, 8, 19, 25};
    int d[4] = {now.hour / 10, now.hour % 10, now.minute / 10, now.minute % 10};
    for (int i = 0; i < 4; i++)
      big_digit(it, d[i], X[i], WHITE);
    if (colon_on) {
      it.filled_rectangle(15, 1, 2, 2, WHITE);
      it.filled_rectangle(15, 4, 2, 2, WHITE);
    }
    return done;
  }
  if (o.face == F_BINARY && valid) {  // hours, minutes, seconds as rows of six bits
    int values[3] = {now.hour, now.minute, now.second};
    Color colours[3] = {Color(255, 40, 40), Color(40, 230, 90), Color(50, 120, 255)};
    for (int row = 0; row < 3; row++)
      for (int bit = 0; bit < 6; bit++)
        it.filled_rectangle(5 + bit * 4, row * 3, 2, 2, (values[row] >> (5 - bit)) & 1 ? colours[row] : Color(35, 35, 35));
    return done;
  }

  bool sheet = (o.face == F_CALENDAR || o.face == F_RINGS) && valid;
  int x0 = sheet ? ICON_W : 0, avail = W - x0;
  std::string text = valid ? now.strftime(o.clock_format) : "--:--";
  int w = text_width(it, font, text.c_str());
  int x = x0 + (avail - w + 1) / 2, y = o.weekday_bar ? o.text_y - 1 : o.text_y;
  it.print(x, y, font, WHITE, text.c_str());
  if (!colon_on) {  // black out each colon; it keeps its width
    for (size_t i = text.find(':'); i != std::string::npos; i = text.find(':', i + 1)) {
      int before = text_width(it, font, text.substr(0, i).c_str());
      it.filled_rectangle(x + before, 0, text_width(it, font, ":"), H - 1, BLACK);
    }
  }
  if (sheet) {  // a calendar sheet with the day of the month
    it.filled_rectangle(0, 0, 9, H, WHITE);
    if (o.face == F_CALENDAR) {
      it.filled_rectangle(0, 0, 9, 2, Color(255, 40, 40));
    } else {
      for (int rx : {1, 2, 6, 7})
        it.draw_pixel_at(rx, 0, BLACK);
    }
    int day = now.day_of_month;
    if (day >= 10)
      small_digit(it, day / 10, 1, 2, BLACK);
    small_digit(it, day % 10, day >= 10 ? 5 : 3, 2, BLACK);
  }
  if (o.weekday_bar)
    draw_weekdays(it, now, sheet ? 10 : 2, sheet ? 2 : 3, H - 1, o.monday_first);
  return done;
}

// The clock's own date, temperature, humidity and battery pages.
inline bool draw_builtin(Canvas &it, esphome::display::BaseFont *font, esphome::ESPTime now, int which,
                         uint32_t elapsed, const Options &o) {
  auto &s = st();
  static const char *const IDS[B_COUNT] = {"", "_date", "_temp", "_hum", "_batt"};
  static const char *const ART[B_COUNT] = {"", ICON_DATE, ICON_TEMP, ICON_HUM, ICON_BATT};
  if (!s.icons.count(IDS[which]))
    set_icon(IDS[which], ART[which], 0, false);  // again after the add-on cleared the icons
  char buf[24] = "--";
  float v = which == B_TEMP ? o.temperature : which == B_HUM ? o.humidity : o.battery;
  Page p;
  p.icon = IDS[which];
  p.ms = to_ms(o.builtin_seconds, 8);
  if (which == B_DATE) {
    if (now.is_valid())
      now.strftime(buf, sizeof(buf), o.date_format);
    p.icon = "";
  } else if (!std::isnan(v)) {
    snprintf(buf, sizeof(buf), which == B_TEMP ? "%.1f°" : "%.0f%%", v);
  }
  if (which == B_BATT && !std::isnan(v))
    p.color = v < 20 ? Color(255, 50, 50) : v < 50 ? Color(255, 200, 40) : Color(60, 230, 110);
  parse_text(buf, p);
  bool done = draw_page(it, font, p, elapsed, o);
  if (which == B_DATE && o.weekday_bar) {  // the page drew the text one row low for this
    it.wipe();
    draw_overlay(it, o.overlay, esphome::millis());
    int w = text_width(it, font, buf);
    it.print((W - w + 1) / 2, o.text_y - 1, font, WHITE, buf);
    draw_weekdays(it, now, 2, 3, H - 1, o.monday_first);
  }
  return done;
}

inline bool draw_slot(Canvas &it, esphome::display::BaseFont *font, esphome::ESPTime now, int slot,
                      uint32_t elapsed, const Options &o) {
  auto &s = st();
  if (slot == B_CLOCK)
    return draw_clock(it, font, now, elapsed, o);
  if (slot < B_COUNT)
    return draw_builtin(it, font, now, slot, elapsed, o);
  if (slot - B_COUNT >= (int) s.pages.size()) {
    it.wipe();
    return true;
  }
  return draw_page(it, font, s.pages[slot - B_COUNT], elapsed, o);
}

// One pixel of a change from the old frame (b) to the new one (a), t from 0 to 1.
inline Color blend(int kind, const Canvas &a, const Canvas &b, int x, int y, float t) {
  int i = y * W + x;
  float e = t * t * (3 - 2 * t);  // eased, for the moving ones
  switch (kind) {
    case T_SLIDE: {
      int shift = e * W;
      return x + shift < W ? b.px[y * W + x + shift] : a.px[y * W + x + shift - W];
    }
    case T_ROLL: {
      int shift = e * H;
      return y + shift < H ? b.px[(y + shift) * W + x] : a.px[(y + shift - H) * W + x];
    }
    case T_FADE: return mix(b.px[i], a.px[i], t);
    case T_DIM: return t < 0.5f ? dim(b.px[i], 1 - 2 * t) : dim(a.px[i], 2 * t - 1);
    case T_WIPE: return x < e * W ? a.px[i] : b.px[i];
    case T_CURTAIN: return std::min(x, W - 1 - x) < e * W / 2 ? a.px[i] : b.px[i];
    case T_SPLIT: return fabsf(x - 15.5f) < e * W / 2 ? a.px[i] : b.px[i];
    case T_BLINDS: return (x % 8) < t * 8 ? a.px[i] : b.px[i];
    case T_DISSOLVE: return (hash(i) & 255) < t * 256 ? a.px[i] : b.px[i];
    case T_BLOCKS: return (hash((y / 2) * 8 + x / 4 + 99) & 255) < t * 256 ? a.px[i] : b.px[i];
    case T_RIPPLE: {
      float dx = x - 15.5f, dy = (y - 3.5f) * 2;
      return sqrtf(dx * dx + dy * dy) < t * 18 ? a.px[i] : b.px[i];
    }
    case T_DIAMOND: return fabsf(x - 15.5f) + fabsf(y - 3.5f) * 2 < t * 24 ? a.px[i] : b.px[i];
    case T_RAIN: {  // each column rolls down in turn, all landing at the end
      float ct = (t - (float) x / W * 0.6f) / 0.4f;
      int shift = (ct < 0 ? 0 : ct > 1 ? 1 : ct) * H;
      return y < shift ? a.px[(y + H - shift) * W + x] : b.px[(y - shift) * W + x];
    }
    case T_FLASH: {
      Color flash(110, 110, 110);
      return t < 0.5f ? mix(b.px[i], flash, 2 * t) : mix(flash, a.px[i], 2 * t - 1);
    }
  }
  return a.px[i];
}

inline void draw(esphome::display::Display &out, esphome::display::BaseFont *font, esphome::ESPTime now,
                 const Options &o) {
  static Canvas a, b;  // a: what shows, b: the page being left during a transition
  auto &s = st();
  for (int i = 0; i < B_COUNT; i++)
    s.show[i] = o.show[i] && (i == B_CLOCK || i == B_DATE || !std::isnan(i == B_TEMP ? o.temperature : i == B_HUM ? o.humidity : o.battery));
  uint32_t ms = esphome::millis();
  bool note = !s.notes.empty();
  if (!o.display_on && !(note && s.notes.front().wakeup)) {
    if (note && !s.notes.front().hold && ms - s.note_started >= s.notes.front().ms)
      dismiss();  // messages still time out while the display is off
    return;
  }
  float t = 1;  // transition progress; 1 = none running
  if (note) {
    if (draw_page(a, font, s.notes.front(), ms - s.note_started, o)) {
      if (s.notes.front().hold && s.notes.size() == 1)
        s.note_started = ms;  // stays, and scrolls again, until dismissed
      else
        dismiss();
    }
  } else if (s.mood) {
    a.wipe(s.mood_color);
  } else {
    if (o.clock_only && s.current != B_CLOCK)
      go(B_CLOCK);
    else if (!o.clock_only && !visible(s.current))
      step(1);
    if (s.transition < 0)
      s.transition = o.transition == T_RANDOM ? 1 + esphome::random_uint32() % (T_RANDOM - 1) : o.transition;
    uint32_t elapsed = ms - s.started, length = s.transition == T_NONE ? 0 : o.transition_ms;
    bool changed = s.prev != s.current;
    if (changed && elapsed < length) {
      t = (float) elapsed / length;
      draw_slot(b, font, now, s.prev, s.prev_elapsed, o);
      draw_slot(a, font, now, s.current, 0, o);
    } else if (draw_slot(a, font, now, s.current, elapsed - (changed ? length : 0), o) && !s.paused &&
               !o.clock_only) {
      step(1);
    }
  }

  for (int y = 0; y < H; y++) {
    for (int x = 0; x < W; x++) {
      Color c = t < 1 ? blend(s.transition, a, b, x, y, t) : a.px[y * W + x];
      out.draw_pixel_at(x, y, o.dim < 1 ? dim(c, o.dim) : c);
    }
  }
  static const int8_t DOTS[3][3][2] = {{{31, 0}, {30, 0}, {31, 1}}, {{31, 3}, {31, 4}, {31, 4}}, {{31, 7}, {30, 7}, {31, 6}}};
  for (int i = 0; i < 3; i++) {
    const Indicator &ind = s.indicators[i];
    if (ind.on && !(ind.blink && (ms / 500) % 2)) {
      float level = (o.dim < 1 ? o.dim : 1) * (ind.fade ? fabsf((ms % 2000) / 1000.0f - 1) : 1);
      for (auto &d : DOTS[i])
        out.draw_pixel_at(d[0], d[1], dim(ind.color, level));
    }
  }
  float pulse = fabsf((ms % 2000) / 1000.0f - 1) * (o.dim < 1 ? o.dim : 1);
  if (o.wifi_down)
    out.draw_pixel_at(0, 0, dim(Color(255, 0, 0), pulse));
  else if (o.ha_down)
    out.draw_pixel_at(0, H - 1, dim(Color(255, 190, 0), pulse));
}

}  // namespace ulanzi

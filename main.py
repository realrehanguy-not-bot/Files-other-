import hashlib
import json
import os
import random
import secrets
import time
from pathlib import Path

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager, SlideTransition
from kivy.uix.textinput import TextInput

__version__ = "1.0.0"

DEFAULT_SAVE = {
    "coins": 0.0,
    "total_earned": 0.0,
    "click_power": 1.0,
    "click_lvl": 1,
    "auto_rate": 0.0,
    "auto_lvl": 0,
    "rebirths": 0,
    "last_saved": 0.0,
}


class CardBox(BoxLayout):
    def __init__(self, bg_rgba=(0.14, 0.16, 0.23, 1), radius=14, **kwargs):
        super().__init__(**kwargs)
        self._bg_rgba = bg_rgba
        self._radius = radius
        with self.canvas.before:
            self._color = Color(*bg_rgba)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius)])
        self.bind(pos=self._sync, size=self._sync)

    def _sync(self, *_):
        self._rect.pos = self.pos
        self._rect.size = self.size


class SaveStore:
    def __init__(self, base_dir: str):
        self.dir = Path(base_dir) / "vault_clicker_saves"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.users_path = self.dir / "users.json"
        if not self.users_path.exists():
            self._write_json(self.users_path, {})

    def _read_json(self, path: Path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    def _write_json(self, path: Path, data):
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    @staticmethod
    def _hash_password(password: str, salt_hex: str) -> str:
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 120_000
        )
        return digest.hex()

    def register_or_login(self, username: str, password: str) -> tuple[bool, str, dict]:
        name = username.strip().lower()
        if len(name) < 2 or not password:
            return False, "Enter a username (2+ chars) and password.", {}

        users = self._read_json(self.users_path, {})
        if name not in users:
            salt = secrets.token_hex(16)
            users[name] = {"salt": salt, "hash": self._hash_password(password, salt)}
            self._write_json(self.users_path, users)
            save = dict(DEFAULT_SAVE)
            save["last_saved"] = time.time()
            self.save_player(name, save)
            return True, f"Created account '{name}'.", save

        rec = users[name]
        if self._hash_password(password, rec["salt"]) != rec["hash"]:
            return False, "Wrong password for that username.", {}

        save = self.load_player(name)
        return True, f"Welcome back, {name}!", save

    def _player_path(self, username: str) -> Path:
        safe = "".join(c for c in username.lower() if c.isalnum() or c in "_-")
        return self.dir / f"save_{safe}.json"

    def load_player(self, username: str) -> dict:
        data = self._read_json(self._player_path(username), {})
        merged = dict(DEFAULT_SAVE)
        merged.update({k: v for k, v in data.items() if k in DEFAULT_SAVE})
        return merged

    def save_player(self, username: str, state: dict) -> None:
        payload = {k: state.get(k, v) for k, v in DEFAULT_SAVE.items()}
        payload["last_saved"] = time.time()
        self._write_json(self._player_path(username), payload)


class AuthScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        root = BoxLayout(orientation="vertical", padding=dp(24), spacing=dp(16))

        root.add_widget(Label(text="VAULT CLICKER", font_size=dp(32), bold=True, size_hint_y=None, height=dp(56)))
        root.add_widget(Label(text="Local accounts + offline progress save", color=(0.7, 0.75, 0.85, 1), size_hint_y=None, height=dp(28)))

        card = CardBox(orientation="vertical", padding=dp(18), spacing=dp(12), size_hint_y=None, height=dp(240))
        self.user_input = TextInput(hint_text="Username", multiline=False, size_hint_y=None, height=dp(48))
        self.pass_input = TextInput(hint_text="Password", password=True, multiline=False, size_hint_y=None, height=dp(48))
        self.msg_label = Label(text="New usernames auto-register on first login.", color=(0.95, 0.8, 0.35, 1), size_hint_y=None, height=dp(36))

        btn_login = Button(text="LOG IN / REGISTER", background_color=(0.2, 0.65, 0.45, 1), size_hint_y=None, height=dp(52))
        btn_login.bind(on_release=self._submit)

        card.add_widget(self.user_input)
        card.add_widget(self.pass_input)
        card.add_widget(self.msg_label)
        card.add_widget(btn_login)
        root.add_widget(card)
        root.add_widget(BoxLayout())
        self.add_widget(root)

    def _submit(self, *_):
        app = App.get_running_app()
        ok, msg, save = app.store.register_or_login(self.user_input.text, self.pass_input.text)
        self.msg_label.text = msg
        if ok:
            self.pass_input.text = ""
            app.start_session(self.user_input.text.strip().lower(), save)


class GameScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        root = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))

        # Top bar: user + logout
        top = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        self.user_lbl = Label(text="Player: -", halign="left", valign="middle")
        self.user_lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        save_btn = Button(text="Save", size_hint_x=None, width=dp(72))
        logout_btn = Button(text="Log Out", background_color=(0.75, 0.25, 0.28, 1), size_hint_x=None, width=dp(92))
        save_btn.bind(on_release=lambda *_: App.get_running_app().persist_now(toast=True))
        logout_btn.bind(on_release=lambda *_: App.get_running_app().logout())
        top.add_widget(self.user_lbl)
        top.add_widget(save_btn)
        top.add_widget(logout_btn)
        root.add_widget(top)

        # Stats card
        stats_card = CardBox(orientation="vertical", padding=dp(12), spacing=dp(4), size_hint_y=None, height=dp(116))
        self.coins_lbl = Label(text="0 COINS", font_size=dp(28), bold=True)
        self.rate_lbl = Label(text="Tap: +1  |  Auto: 0/s  |  Rebirths: 0", color=(0.75, 0.85, 0.95, 1))
        self.combo_lbl = Label(text="Combo: x1.0", color=(1, 0.72, 0.25, 1))
        stats_card.add_widget(self.coins_lbl)
        stats_card.add_widget(self.rate_lbl)
        stats_card.add_widget(self.combo_lbl)
        root.add_widget(stats_card)

        # Click arena with floating popups
        self.arena = FloatLayout(size_hint_y=0.45)
        self.vault_btn = Button(
            text="CRACK\nVAULT",
            font_size=dp(24),
            bold=True,
            size_hint=(0.62, 0.72),
            pos_hint={"center_x": 0.5, "center_y": 0.5},
            background_color=(0.18, 0.52, 0.92, 1),
        )
        self.vault_btn.bind(on_press=self._on_crack)
        self.arena.add_widget(self.vault_btn)
        root.add_widget(self.arena)

        # Upgrades + Rebirth grid
        grid = GridLayout(cols=3, spacing=dp(8), size_hint_y=None, height=dp(68))
        self.btn_tap = Button(text="Tap +1\n(25)")
        self.btn_auto = Button(text="Bot +1/s\n(60)")
        self.btn_rebirth = Button(text="Rebirth\n(5,000)", background_color=(0.58, 0.25, 0.78, 1))
        self.btn_tap.bind(on_release=self._buy_tap)
        self.btn_auto.bind(on_release=self._buy_auto)
        self.btn_rebirth.bind(on_release=self._do_rebirth)
        grid.add_widget(self.btn_tap)
        grid.add_widget(self.btn_auto)
        grid.add_widget(self.btn_rebirth)
        root.add_widget(grid)

        self.add_widget(root)

    def _tap_cost(self, s: dict) -> float:
        return round(25 * (1.45 ** (s["click_lvl"] - 1)), 1)

    def _auto_cost(self, s: dict) -> float:
        return round(60 * (1.5 ** s["auto_lvl"]), 1)

    def _rebirth_cost(self, s: dict) -> float:
        return 5000.0 * (2.5 ** s["rebirths"])

    def _multiplier(self, s: dict, combo: float) -> float:
        return (1.0 + 0.5 * s["rebirths"]) * combo

    def _spawn_popup(self, text: str):
        lbl = Label(
            text=text,
            font_size=dp(20),
            bold=True,
            color=(0.4, 1.0, 0.65, 1),
            size_hint=(None, None),
            size=(dp(140), dp(40)),
            pos=(
                self.vault_btn.center_x + random.uniform(-dp(60), dp(60)),
                self.vault_btn.center_y + random.uniform(-dp(20), dp(40)),
            ),
        )
        self.arena.add_widget(lbl)
        anim = Animation(y=lbl.y + dp(75), opacity=0, duration=0.65)
        anim.bind(on_complete=lambda *_: self.arena.remove_widget(lbl))
        anim.start(lbl)

    def _on_crack(self, *_):
        app = App.get_running_app()
        now = time.time()
        app.combo = min(3.0, app.combo + 0.15) if (now - app.last_tap) < 1.1 else 1.0
        app.last_tap = now

        gain = app.state["click_power"] * self._multiplier(app.state, app.combo)
        app.state["coins"] += gain
        app.state["total_earned"] += gain
        self._spawn_popup(f"+{gain:.1f}")
        self.refresh_ui()

    def _buy_tap(self, *_):
        app = App.get_running_app()
        cost = self._tap_cost(app.state)
        if app.state["coins"] >= cost:
            app.state["coins"] -= cost
            app.state["click_lvl"] += 1
            app.state["click_power"] += 1.0
            app.persist_now()
            self.refresh_ui()

    def _buy_auto(self, *_):
        app = App.get_running_app()
        cost = self._auto_cost(app.state)
        if app.state["coins"] >= cost:
            app.state["coins"] -= cost
            app.state["auto_lvl"] += 1
            app.state["auto_rate"] += 1.0
            app.persist_now()
            self.refresh_ui()

    def _do_rebirth(self, *_):
        app = App.get_running_app()
        cost = self._rebirth_cost(app.state)
        if app.state["coins"] < cost:
            return
        rebirths = app.state["rebirths"] + 1
        app.state = dict(DEFAULT_SAVE)
        app.state["rebirths"] = rebirths
        app.persist_now(toast=True)
        self.refresh_ui()

    def refresh_ui(self):
        app = App.get_running_app()
        s = app.state
        self.user_lbl.text = f"Player: {app.username}"
        self.coins_lbl.text = f"{s['coins']:,.1f} COINS"
        self.rate_lbl.text = (
            f"Tap: +{s['click_power']:.0f}  |  Auto: {s['auto_rate']:.0f}/s  |  Rebirths: {s['rebirths']}"
        )
        self.combo_lbl.text = f"Combo: x{app.combo:.2f} (Rebirth bonus: x{1 + 0.5 * s['rebirths']:.1f})"
        self.btn_tap.text = f"Tap +1\n({self._tap_cost(s):,.0f})"
        self.btn_auto.text = f"Bot +1/s\n({self._auto_cost(s):,.0f})"
        self.btn_rebirth.text = f"Rebirth\n({self._rebirth_cost(s):,.0f})"


class VaultClickerApp(App):
    def build(self):
        Window.clearcolor = (0.07, 0.08, 0.12, 1)
        self.store = SaveStore(self.user_data_dir)
        self.username: str | None = None
        self.state = dict(DEFAULT_SAVE)
        self.combo = 1.0
        self.last_tap = 0.0

        self.sm = ScreenManager(transition=SlideTransition())
        self.auth_screen = AuthScreen(name="auth")
        self.game_screen = GameScreen(name="game")
        self.sm.add_widget(self.auth_screen)
        self.sm.add_widget(self.game_screen)

        Clock.schedule_interval(self._tick, 1.0)
        Clock.schedule_interval(lambda *_: self.persist_now(), 15.0)
        return self.sm

    def start_session(self, username: str, save: dict):
        self.username = username
        self.state = save
        self.combo = 1.0

        # Offline earnings (capped at 2 hours)
        elapsed = min(7200.0, max(0.0, time.time() - save.get("last_saved", time.time())))
        offline_gain = elapsed * save.get("auto_rate", 0.0) * (1.0 + 0.5 * save.get("rebirths", 0))
        if offline_gain >= 1.0:
            self.state["coins"] += offline_gain
            Popup(
                title="Offline Loot",
                content=Label(text=f"Earned +{offline_gain:,.1f} coins while away!"),
                size_hint=(0.78, 0.32),
            ).open()

        self.game_screen.refresh_ui()
        self.sm.transition.direction = "left"
        self.sm.current = "game"

    def logout(self):
        self.persist_now()
        self.username = None
        self.state = dict(DEFAULT_SAVE)
        self.sm.transition.direction = "right"
        self.sm.current = "auth"

    def persist_now(self, toast: bool = False):
        if not self.username:
            return
        self.store.save_player(self.username, self.state)
        if toast:
            Popup(
                title="Saved",
                content=Label(text=f"Progress saved for {self.username}."),
                size_hint=(0.7, 0.25),
            ).open()

    def on_pause(self):
        self.persist_now()
        return True

    def on_stop(self):
        self.persist_now()

    def _tick(self, _dt):
        if not self.username or self.sm.current != "game":
            return
        now = time.time()
        if (now - self.last_tap) > 1.2 and self.combo > 1.0:
            self.combo = max(1.0, self.combo - 0.2)
        if self.state["auto_rate"] > 0:
            gain = self.state["auto_rate"] * (1.0 + 0.5 * self.state["rebirths"])
            self.state["coins"] += gain
            self.state["total_earned"] += gain
        self.game_screen.refresh_ui()


if __name__ == "__main__":
    VaultClickerApp().run()

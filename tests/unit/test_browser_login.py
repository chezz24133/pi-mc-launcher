from __future__ import annotations

import base64
import hashlib
import io
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from pi_mc_launcher.core import browser_login  # noqa: E402
from pi_mc_launcher.core.accounts import Account  # noqa: E402

APP = "01234567-89ab-cdef-0123-456789abcdef"


class Browser:
    """Goes to Microsoft's page and comes back with an answer."""

    def __init__(self, **answer: str) -> None:
        self.answer, self.asked, self.pages = answer, {}, []

    def __call__(self, url: str) -> None:
        self.asked = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        threading.Thread(target=self.come_back, daemon=True).start()

    def get(self, path: str, **query: str) -> int:
        address = self.asked["redirect_uri"].replace("localhost", "127.0.0.1")
        try:
            with urllib.request.urlopen(f"{address}{path}?{urllib.parse.urlencode(query)}", timeout=5) as page:
                self.pages.append(page.read().decode())
                return page.status
        except urllib.error.HTTPError as exc:
            exc.close()
            return exc.code

    def come_back(self) -> None:
        self.wrong = [self.get("/", code="stolen", state="wrong"), self.get("/", code="stolen"), self.get("/favicon.ico")]
        self.get("/", state=self.asked["state"], **self.answer)


class SignIn(unittest.TestCase):
    def sign_in(self, browser: Browser, post=None, exchange=None) -> Account:
        self.post = post or mock.Mock(return_value={"access_token": "ms", "refresh_token": "again"})
        self.exchange = exchange or mock.Mock(return_value=Account("Ann", "id", "msa"))
        with mock.patch.object(browser_login, "_form_post_json", self.post), mock.patch.object(
            browser_login, "exchange_microsoft_token", self.exchange
        ):
            return browser_login.sign_in(APP, browser, seconds=10)

    def test_the_code_becomes_an_account(self) -> None:
        browser = Browser(code="secret-code")
        self.assertEqual(self.sign_in(browser).username, "Ann")
        self.assertEqual(browser.wrong, [404, 404, 404])
        form = self.post.call_args[0][1]
        self.assertEqual((form["code"], form["redirect_uri"]), ("secret-code", browser.asked["redirect_uri"]))
        proof = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(browser.asked["code_challenge"], proof)
        self.exchange.assert_called_once_with("ms", refresh_token="again", client_id=APP)
        self.assertNotIn("secret-code", "".join(browser.pages))

    def test_no_thanks(self) -> None:
        with self.assertRaises(browser_login.Cancelled):
            self.sign_in(Browser(error="access_denied"))
        with self.assertRaisesRegex(RuntimeError, "bad thing"):
            self.sign_in(Browser(error="server_error", error_description="bad thing"))
        with self.assertRaises(browser_login.Cancelled):
            browser_login.sign_in(APP, lambda url: None, cancelled=lambda: True)
        with self.assertRaises(ValueError):
            browser_login.sign_in("not an id", lambda url: self.fail("opened a page"))

    def test_an_app_that_mojang_does_not_know(self) -> None:
        url = "https://api.minecraftservices.com/authentication/login_with_xbox"
        refused = mock.Mock(side_effect=urllib.error.HTTPError(url, 403, "Forbidden", None, io.BytesIO(b"{}")))
        with self.assertRaisesRegex(RuntimeError, "Mojang has not approved"):
            self.sign_in(Browser(code="x"), exchange=refused)


if __name__ == "__main__":
    unittest.main()

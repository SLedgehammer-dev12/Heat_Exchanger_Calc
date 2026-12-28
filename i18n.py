"""Internationalisation support via gettext with session-safe ContextVar lookup.

Usage::

    from i18n import _, set_language
    print(_("Heat Exchanger"))
    set_language("en")

Translations live in ``locale/<lang>/LC_MESSAGES/messages.mo``.
"""

import contextvars
import gettext
import os

_LOCALE_DIR = os.path.join(os.path.dirname(__file__), "locale")
SUPPORTED_LANGUAGES = ("tr", "en")
_LANG_VAR: contextvars.ContextVar[str] = contextvars.ContextVar("hxcalc_lang", default="tr")
_TRANSLATORS: dict[str, gettext.NullTranslations] = {}


def _get_translator(lang: str | None = None) -> gettext.NullTranslations:
    code = lang or _LANG_VAR.get()
    if code not in _TRANSLATORS:
        try:
            _TRANSLATORS[code] = gettext.translation("messages", localedir=_LOCALE_DIR, languages=[code], fallback=True)
        except Exception:
            _TRANSLATORS[code] = gettext.NullTranslations()
    return _TRANSLATORS[code]


def _(message: str) -> str:
    """Translate *message* using the active context language."""
    return _get_translator().gettext(message)


def set_language(lang: str) -> str:
    """Set active translation language for the current thread/context."""
    _LANG_VAR.set(lang)
    return lang


def get_language() -> str:
    """Return active translation language for the current thread/context."""
    return _LANG_VAR.get()

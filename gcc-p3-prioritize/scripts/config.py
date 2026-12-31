"""Thin wrapper over gcc-common/config.py for gcc-p3-prioritize."""
import importlib.util
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(_ROOT, "config.json")

# Load under a distinct name: "import config" here would find this module.
_spec = importlib.util.spec_from_file_location(
    "gcc_common_config", os.path.join(os.path.dirname(_ROOT), "gcc-common", "config.py"))
_common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_common)

secret = _common.secret
api_key = _common.api_key


# Same signature as gcc-common's load(): gcc-common scripts loaded from this
# skill (imap-append.py via send-reports.py) find this module as "config".
def load(path=DEFAULT, required=("release",), need_mail=False, extra_defaults=None):
    return _common.load(
        path,
        required=required,
        need_mail=need_mail,
        extra_defaults={"mail_folder": "gcc-p3-prioritize", **(extra_defaults or {})},
    )

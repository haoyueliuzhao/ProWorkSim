"""Optional pytest root-case observation of a preregistered public call and its actual input."""

import configparser
import hashlib
import os
import stat
import shutil
import sys


def _repair_option(args, name):
    if not isinstance(args, (tuple, list)) or not all(type(v) is str for v in args):
        return None
    values = []
    for i, word in enumerate(args):
        if word == name and i + 1 < len(args):
            values.append(args[i + 1])
        elif word.startswith(name + "="):
            values.append(word[len(name) + 1 :])
    return values[0] if len(values) == 1 else None


def _repair_value(raw, route, cwd=None):
    value = _repair_option(raw, route["option"]) if route.get("option") else raw
    if type(value) not in (str, int):
        return None
    if route.get("ini"):
        # Read only a bounded regular public configuration in the isolated test environment.
        if type(value) is not str:
            return None
        path = os.path.realpath(os.path.join(cwd or os.getcwd(), value))
        roots = (
            os.path.realpath(os.getcwd()),
            os.path.realpath(os.environ.get("TMPDIR") or "/tmp"),
        )
        if not any(path.startswith(root.rstrip("/") + "/") for root in roots):
            return None
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            props = os.fstat(f.fileno())
            if not stat.S_ISREG(props.st_mode) or props.st_size > 131072:
                return None
            src = f.read(131073)
        if len(src) > 131072:
            return None
        cfg = configparser.RawConfigParser()
        cfg.read_string(src.decode("utf-8-sig"))
        key = route["ini"]["key"]
        sections = [
            s
            for s in cfg.sections()
            if s.casefold() == route["ini"]["section"].casefold() and cfg.has_option(s, key)
        ]
        if len(sections) != 1:
            return None
        value = cfg.get(sections[0], key)
    return str(value).strip()


def _repair_case(self, item):
    goal = _PWS_REPAIR_OBJECTIVE
    route = goal["route"]
    original = sys.getprofile()
    if not self.run or self.run.get("parent_run_id") or original is not None:
        yield
        return
    values = set()
    node = item.nodeid
    invocation = self.current.get(node)
    incomplete = False

    children = {}

    def observe(value):
        nonlocal incomplete
        if value is None:
            incomplete = True
        elif value == str(goal["target"]):
            values.add("target")
        elif goal["control"] == "different" or (
            value.isascii() and value.isdigit() and len(value) < 12 and int(value) > 0
        ):
            values.add("control:" + hashlib.sha256(value.encode()).hexdigest()[:16])
        else:
            incomplete = True

    def profile(frame, event, arg):
        nonlocal incomplete
        module = frame.f_globals.get("__name__")
        if module not in (route["module"], "subprocess") or event not in ("call", "return"):
            return
        name = frame.f_code.co_name
        try:
            if os.getpid() != self.run["pid"] or not _stack() or _stack()[-1] is not self.run:
                return
            if (
                module == "subprocess"
                and route.get("command")
                and event == "return"
                and name in ("__init__", "wait", "communicate", "poll")
            ):
                child = frame.f_locals.get("self")
                if child is None or not getattr(child, "pid", None):
                    return
                if name == "__init__":
                    args = child.args
                    if (
                        not isinstance(args, (list, tuple))
                        or not args
                        or not all(type(x) is str for x in args)
                    ):
                        return
                    program = shutil.which(args[0])
                    expected = shutil.which(route["command"])
                    if (
                        program
                        and expected
                        and os.path.realpath(program) == os.path.realpath(expected)
                    ):
                        rest = args[1:]
                    elif (
                        program
                        and os.path.realpath(program) == os.path.realpath(sys.executable)
                        and list(args[1:3]) == ["-m", route["command"]]
                    ):
                        rest = args[3:]
                    else:
                        return
                    children[child.pid] = _repair_value(rest, route, frame.f_locals.get("cwd"))
                elif child.pid in children and type(child.returncode) is int:
                    observe(children.pop(child.pid))
                return
            if (
                module != route["module"]
                or event != "call"
                or name != route["callable"].rsplit(".", 1)[-1]
            ):
                return
            if "." in route["callable"]:
                cls = route["callable"].rsplit(".", 1)[0]
                obj = frame.f_locals.get("self")
                if obj is None or not any(
                    c.__qualname__ == cls and c.__module__ == module for c in type(obj).__mro__
                ):
                    return
            observe(_repair_value(frame.f_locals.get(route["parameter"]), route))
        except (OSError, ValueError, TypeError, UnicodeError, configparser.Error):
            incomplete = True

    sys.setprofile(profile)
    try:
        yield
    finally:
        intact = sys.getprofile() is profile
        if intact:
            sys.setprofile(original)
        self.__dict__.setdefault("_repair_observed", {})[(node, invocation)] = dict(
            objective=goal["id"], complete=intact and not incomplete, values=sorted(values)
        )


_repair_old_configure = pytest_configure
_repair_old_report = PytestSessionObserver.pytest_runtest_logreport


def _repair_report(self, report):
    _repair_old_report(self, report)
    k = (report.nodeid, self.current.get(report.nodeid, 0))
    data = self.__dict__.get("_repair_observed", {}).pop(k, None) if report.when == "call" else None
    if data is not None and (*k, "call") in self.reports:
        self.reports[(*k, "call")]["repair_inputs"] = data


def pytest_configure(config):
    import pytest

    PytestSessionObserver.pytest_runtest_call = pytest.hookimpl(hookwrapper=True)(_repair_case)
    PytestSessionObserver.pytest_runtest_logreport = _repair_report
    return _repair_old_configure(config)

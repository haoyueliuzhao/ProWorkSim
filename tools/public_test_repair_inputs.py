"""Optional pytest root-case observation of a preregistered public call and its actual input."""

# This source is appended to the native session observer, which provides the hook, stack and goal.
# ruff: noqa: F821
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
            if (
                route["ini"].get("globally_dispatched")
                or s.casefold() == route["ini"]["section"].casefold()
            )
            and cfg.has_option(s, key)
        ]
        if len(sections) != 1:
            return None
        value = cfg.get(sections[0], key)
    return str(value).strip()


def _repair_case(self, item):
    goal = _PWS_REPAIR_OBJECTIVE
    route = goal["route"]
    original = sys.getprofile()
    previous_trace = sys.gettrace()
    if (
        not self.run
        or self.run.get("parent_run_id")
        or original is not None
        or previous_trace is not None
    ):
        yield
        return
    values = set()
    node = item.nodeid
    invocation = self.current.get(node)
    incomplete = False

    children = {}
    active_frames = set()
    observed_in_process = False
    modules = frozenset(goal.get("activity_modules", ()))
    effective = route.get("effective_setting", {})
    applied = set()
    activity = {}
    activity_complete = True
    root_prefix = os.path.realpath(os.getcwd()).rstrip("/") + "/"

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
        nonlocal incomplete, activity_complete, observed_in_process
        module = frame.f_globals.get("__name__")
        if (
            active_frames
            and event == "call"
            and module in modules
            and os.getpid() == self.run["pid"]
            and _stack()
            and _stack()[-1] is self.run
        ):
            code = frame.f_code
            if code.co_filename.startswith(root_prefix):
                if (
                    effective
                    and module == effective["module"]
                    and code.co_name == effective["method"]
                ):
                    obj = frame.f_locals.get("self")
                    if obj is not None and any(
                        c.__qualname__ == effective["class"] and c.__module__ == module
                        for c in type(obj).__mro__
                    ):
                        value = vars(obj).get(effective["attribute"])
                        if type(value) in (int, str):
                            value = str(value)
                            applied.add(
                                "target"
                                if value == str(goal["target"])
                                else "control:" + hashlib.sha256(value.encode()).hexdigest()[:16]
                            )
                if not code.co_name.startswith("<"):
                    k = module + ":" + str(code.co_firstlineno)
                    if k in activity or len(activity) < 128:
                        activity[k] = activity.get(k, 0) + 1
                    else:
                        activity_complete = False
        if event == "return" and id(frame) in active_frames:
            active_frames.discard(id(frame))
            return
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
            value = _repair_value(frame.f_locals.get(route["parameter"]), route)
            observe(value)
            if value is not None:
                active_frames.add(id(frame))
                observed_in_process = True
        except (OSError, ValueError, TypeError, UnicodeError, configparser.Error):
            incomplete = True

    case_code = getattr(getattr(item, "obj", None), "__code__", None)
    lines = set()

    def case_trace(frame, event, arg):
        nonlocal incomplete
        if frame.f_code is not case_code:
            return None
        if event == "line":
            if len(lines) < 512:
                lines.add(frame.f_lineno)
            elif frame.f_lineno not in lines:
                incomplete = True
        return case_trace

    sys.settrace(case_trace)
    sys.setprofile(profile)
    try:
        yield
    finally:
        intact = sys.getprofile() is profile and sys.gettrace() is case_trace
        if sys.getprofile() is profile:
            sys.setprofile(original)
        if sys.gettrace() is case_trace:
            sys.settrace(previous_trace)
        if values or incomplete:
            self.__dict__.setdefault("_repair_observed", {})[(node, invocation)] = dict(
                objective=goal["id"],
                complete=intact and not incomplete and (not applied or applied == values),
                values=sorted(values),
                case_lines=sorted(lines),
                applied_values=sorted(applied),
                activity=activity,
                activity_complete=bool(modules)
                and observed_in_process
                and intact
                and activity_complete
                and not incomplete,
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

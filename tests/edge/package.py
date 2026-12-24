"""One stand-in for all modules of the plugin's package, so that tests can redirect a setting wherever it was imported to."""
import importlib, sys


class Package:
    """`m.X` is X of whichever module has it; `m.X = value` sets it in every module that has it."""

    def _having(self, name):
        found = [module for key, module in sorted(sys.modules.items())
                 if key.startswith("msgcode.") and name in vars(module)]
        if not found:  # a mistyped setting must not leave the real one in use
            raise AttributeError(f"no module of the plugin has {name}")
        return found

    def __getattr__(self, name):
        first, *others = [vars(module)[name] for module in self._having(name)]
        if any(value is not first for value in others):
            raise AttributeError(f"the plugin's modules have different values for {name}")
        return first

    def __setattr__(self, name, value):
        for module in self._having(name):
            setattr(module, name, value)

    def modules_with(self, values):
        """["module.name"] of every text that still contains one of these paths."""
        return [f"{key}.{name}" for key, module in sorted(sys.modules.items()) if key.startswith("msgcode.")
                for name, value in vars(module).items() if isinstance(value, str) and name != "__doc__"
                and any(path in value for path in values)]


def load(plugin):
    """The package in this plugin folder."""
    sys.path.insert(0, plugin)
    importlib.import_module("msgcode.app")  # imports all the others
    package = Package()
    default = {name: bounds[0] for name, bounds in package.BOUNDS.items()}  # not the settings of whoever runs the tests
    package.MAX_HOPS, package.PAIR_LIMIT = default["max_hops"], default["messages_per_session"]
    package.TOTAL_LIMIT, package.NAG_EVERY = default["messages_total"], default["reminder_minutes"] * 60
    return package

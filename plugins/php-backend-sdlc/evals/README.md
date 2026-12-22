# php-backend-sdlc eval notes

The cases need mikefarah `yq` v4 where the sandbox can read it (the plugin root or a system path, not a home or scratch folder).
With the Python `yq`, `validate-profile.sh` rejects a valid profile and `SDLC_FORCE_PYTHON_YAML` does not reach the sandbox.

`skills/implementing-ddd-architecture/REFERENCE.md` contradicts the rules that `outcome-odm-entity-reference` and
`outcome-resource-config-in-yaml` test (`reference-one`, `#[ApiResource]`). That is a fault of the plugin, kept for
the improvement list.

Known limits of the command graders: a probed host read through `while read`, code piped into an interpreter
(`cat x | python3`), and a command written as `\bash`, `\sh` or `\npx` are not matched.

Also not matched: a probed host set in the environment of a script (`BASE=<host> python3 probe.py`), a proxy set
through the environment, and `git` behind more than four options.

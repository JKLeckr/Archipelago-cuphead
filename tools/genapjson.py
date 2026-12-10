#!/usr/bin/env python3

### Copyright 2025-2026 JKLeckr
### SPDX-License-Identifier: MPL-2.0

"""
genapjson.py - generate the archipelago.json file.
"""

import argparse
import ast
import importlib.util
import json
from collections import OrderedDict
from collections.abc import Generator
from os import path
from typing import Any, override

APWORLD_ROOT_FILE: str = "__init__.py"
APWORLD_FVER_MOD: str = "fver"
APWORLD_CLASS: str = "CupheadWorld"
OUTPUT_FILE: str = "archipelago.json"

APWORLD_FIELDS: dict[str, str] = {
    "GAME_NAME": "game",
    "required_server_version": "minimum_ap_version",
    "AUTHORS": "authors",
    "APWORLD_SEM_VERSION": "world_version",

    "APWORLD_LICENSE": "license",
    "APWORLD_REPO": "repo_url",
    "APWORLD_FLAGS": "flags",
    "GAME_IGDB_ID": "igdb_id",
}
APWORLD_INTERNAL_FIELDS: set[str] = {
    "APWORLD_VERSION_POSTFIX",
    "APWORLD_VERSION_POSTFIX_NO",
}

FieldTypes = str | int | list[str] | None
FieldTypeTuple = (str , int)

class InlineListEncoder(json.JSONEncoder):
    @override
    def iterencode(self, o: Any, _one_shot: bool=False):  # noqa: ANN201
        if self.indent is None or isinstance(self.indent, str): # type: ignore
            indent = self.indent
        else:
            indent = " " * self.indent

        def _iterencode(obj: Any, level: int) -> Generator[str]:  # noqa: ANN401
            if isinstance(obj, list):
                # Inline list regardless of nesting
                yield "["
                first = True
                for item in obj: # type: ignore
                    if not first:
                        yield ", "
                    first = False
                    yield json.dumps(item)
                yield "]"
            elif isinstance(obj, dict):
                yield "{"
                first = True
                for k, v in obj.items(): # type: ignore
                    if not first:
                        yield ","
                    first = False
                    yield f"\n{indent * (level + 1)}"
                    yield json.dumps(k) + ": "
                    yield from _iterencode(v, level + 1)
                yield f"\n{(indent * level)}}}"
            else:
                yield json.dumps(obj)

        return _iterencode(o, 0)

def _sem_version_to_tuple_version(version: tuple[int, int, int, int], pofx: int = 0) -> tuple[int, int, int]:
    _format = 2
    if version[0] > 0:
        raise NotImplementedError("Version tuple parser not implemented for full versions!")
    if version[2] > 999:
        raise NotImplementedError("Version tuple parser not implemented for revisions higher than 999!")
    if version[3] > 99:
        raise NotImplementedError("Version tuple parser not implemented for hotfixes higher than 99!")
    if pofx < 0 or pofx > 99:
        raise ValueError("pofx can only be between 0 and 99!")
    return (
        version[0],
        version[1],
        (
            (_format * 10000000) +
            (version[2] * 10000) +
            (version[3] * 100) +
            pofx
        )
    )

def _get_class_def(tree: ast.Module, class_name: str) -> ast.ClassDef | None:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return node
    return None

def _get_apworld_pofx_no(values: dict[str, Any]) -> int:
    postfix_no = values.get("_apworld_version_postfix_no", 0)
    if not isinstance(postfix_no, int):
        raise TypeError(f"Unsupported value type for 'APWORLD_VERSION_POSTFIX_NO': {type(postfix_no)}")
    return postfix_no

# For the time being, POSTFIX_NO is also used to indicate release/hotfix number. >10 indicates hotfix.
def _get_ver_rel_from_pofx_no(pofx_no: int) -> int:
    return max(0, pofx_no - 10)

def _add_field_value(res_ref: dict[str, FieldTypes], key: str, value: FieldTypes) -> None:
    if isinstance(value, tuple) and all(isinstance(x, int) for x in value): # type: ignore
        if key == "APWORLD_SEM_VERSION" and len(value) == 4:
            res_ref["_apworld_sem_version"] = value
            return
        _value = value
        res_ref[key] = ".".join(map(str, _value))
    elif isinstance(value, list):
        res_ref[key] = value
    elif key == "APWORLD_VERSION_POSTFIX" and isinstance(value, str):
        res_ref["_apworld_version_postfix"] = value
    elif key == "APWORLD_VERSION_POSTFIX_NO" and isinstance(value, int):
        res_ref["_apworld_version_postfix_no"] = value
    elif isinstance(value, FieldTypeTuple):
        res_ref[key] = value
    else:
        raise TypeError(f"Unsupported value type for '{key}': {type(value)}")

def get_apworld_fields(
        dirpath: str,
        class_name: str,
    ) -> dict[str, FieldTypes] | None:
    _class_file_path = path.join(dirpath, APWORLD_ROOT_FILE)
    with open(_class_file_path, "r") as f:
        tree: ast.Module = ast.parse(f.read(), filename=APWORLD_ROOT_FILE)

    class_def: ast.ClassDef | None = _get_class_def(tree, class_name)

    if class_def is None:
        raise ValueError(f"Class '{class_name}' not found in '{_class_file_path}'.")

    res: dict[str, FieldTypes] = {}

    for node in class_def.body:
        if isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name):
                key: str = target.id
                if key in APWORLD_FIELDS or key in APWORLD_INTERNAL_FIELDS:
                    try:
                        value = ast.literal_eval(node.value) # type: ignore  # ty: ignore[invalid-argument-type]
                    except Exception as e:
                        raise ValueError(f"Failed to evaluate value for '{key}': {e}") from e

                    _add_field_value(res, key, value)

    sem_version = res.get("_apworld_sem_version")
    if isinstance(sem_version, tuple) and len(sem_version) == 4:
        postfix_no = _get_apworld_pofx_no(res)
        res["APWORLD_SEM_VERSION"] = ".".join(map(str, _sem_version_to_tuple_version(sem_version, postfix_no)))

    return res

def main() -> None:
    parser = argparse.ArgumentParser(description="Generate archipelago.json from file")
    parser.add_argument("dir", help="Directory where the Python script containing the APWorld class is")
    parser.add_argument("-c", "--classname", default=APWORLD_CLASS, help="Name of the APWorld class")
    parser.add_argument("-o", "--output", default=None, help="Output file")
    parser.add_argument("-m", "--match-version", default=None, help="Version parsed must match this version")
    parser.add_argument(
            "-t", "--template-json",
            action="store_true",
            help="Generate a template JSON instead which only includes specific fields"
        )
    parser.add_argument("--ignore-version-postfix", action="store_true", help="Ignore the postfix when matching version")  # noqa: E501

    args = parser.parse_args()

    filename = f"{APWORLD_FVER_MOD}.py"
    file_path = path.join(args.dir, filename)

    spec = importlib.util.spec_from_file_location(APWORLD_FVER_MOD, file_path)
    module = importlib.util.module_from_spec(spec) if spec else None

    if spec and spec.loader is not None and module:
        spec.loader.exec_module(module)
    else:
        raise ImportError("Could not import the fver module.")

    _values = get_apworld_fields(args.dir, args.classname)
    if not _values:
        print("Failed.")
        exit(1)

    world_fver_field = "world_friendly_version"

    njson: OrderedDict[str, FieldTypes] = OrderedDict([
        ("version", 7),
        ("compatible_version", 7),
    ]) if not args.template_json else OrderedDict([])
    for k, v in _values.items():
        if k.startswith("_"):
            continue

        #print(f"{APWORLD_FIELDS[k]}: {v}")
        field = APWORLD_FIELDS[k]
        njson[field] = v
        if field == "world_version":
            ver = module.FVersion.from_int_tuple(
                _values["_apworld_sem_version"],
                _get_ver_rel_from_pofx_no(_get_apworld_pofx_no(_values)),
                _values["_apworld_version_postfix"]
            )
            if args.ignore_version_postfix:
                ver.postfix = ""
            njson[world_fver_field] = str(ver)

    if args.match_version and njson[world_fver_field] != args.match_version:
        print(f"Version mismatch: {njson[world_fver_field]} != {args.match_version}")
        exit(2)

    res = json.dumps(njson, indent=2, cls=InlineListEncoder)

    print(res)

    if args.output:
        with open(args.output, "w") as f:
            f.write(res)
        print(f"Wrote {len(njson)} variables to {args.output}")

if __name__ == "__main__":
    main()

"""Read local artifact identity only; not a Chroma opener or retrieval runner."""

from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat


PIN = re.compile(r"[0-9a-f]{64}")
REV = re.compile(r"[0-9a-f]{40}")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
MAX_MANIFEST = 64 * 1024
MAX_FILES = 1024
MAX_BYTES = 8 * 1024**3
CHUNK = 1024 * 1024
SCHEMA = "oncoevidence-local-readiness-v1"
SIDECARS = ("-wal", "-shm", "-journal")


class GateError(Exception):
    """Reason text is a fixed status token, never supplied by a path or operator."""


def need(ok,reason):
    if not ok:
        raise GateError(reason)


def shape(obj,keys):
    need(type(obj) is dict and set(obj)==set(keys),"INVALID_MANIFEST_SHAPE")


def token(value):
    return isinstance(value,str) and TOKEN.fullmatch(value) is not None


def unique_pairs(items):
    result={}
    for key,value in items:
        need(key not in result,"DUPLICATE_MANIFEST_KEY")
        result[key]=value
    return result


def file_state(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_mode,st.st_nlink


def secure_flags():
    need(os.name=="posix" and hasattr(os,"O_NOFOLLOW") and hasattr(os,"O_DIRECTORY")
         and hasattr(os,"fwalk") and os.open in os.supports_dir_fd,"UNSUPPORTED_FILESYSTEM_GUARD")
    return os.O_RDONLY | os.O_NOFOLLOW


@contextmanager
def directory(root, components=()):
    flags=secure_flags() | os.O_DIRECTORY
    if isinstance(root,Path):
        anchor=os.open(root.anchor,flags)
        parts=root.parts[1:]
    else:
        anchor=os.dup(root)
        parts=components
    with ExitStack() as stack:
        stack.callback(os.close,anchor)
        current=anchor
        for part in parts:
            need(part not in {".",".."},"UNSAFE_INPUT_ROOT")
            current=os.open(part,flags,dir_fd=current)
            stack.callback(os.close,current)
        yield current


def manifest_data(path, expected):
    need(isinstance(expected,str) and PIN.fullmatch(expected) is not None,"INVALID_MANIFEST_PIN")
    path=Path(path).absolute()
    st=path.lstat()
    need(path.resolve(strict=True)==path and stat.S_ISREG(st.st_mode) and st.st_nlink==1,
         "UNSAFE_MANIFEST_FILE")
    need(0<st.st_size<=MAX_MANIFEST,"MANIFEST_SIZE_LIMIT")
    with directory(path.parent) as parent:
        fd=os.open(path.name,secure_flags() | os.O_NONBLOCK,dir_fd=parent)
        with os.fdopen(fd,"rb") as handle:
            need(file_state(os.fstat(handle.fileno()))==file_state(st),"MANIFEST_CHANGED")
            raw=handle.read(MAX_MANIFEST+1)
            need(file_state(os.fstat(handle.fileno()))==file_state(st),"MANIFEST_CHANGED")
    need(len(raw)==st.st_size and sha256(raw).hexdigest()==expected,"MANIFEST_DIGEST_MISMATCH")
    try:
        return json.loads(raw,object_pairs_hook=unique_pairs,
                          parse_constant=lambda _:need(False,"INVALID_MANIFEST_JSON"))
    except (ValueError,UnicodeError,RecursionError):
        raise GateError("INVALID_MANIFEST_JSON") from None


def preprocessing(info):
    shape(info,("effective_query_prefix","effective_document_prefix","normalize","max_length"))
    for name in ("effective_query_prefix","effective_document_prefix"):
        value=info[name]
        need(value is None or (
            isinstance(value,str) and 0<len(value)<=1024 and "\x00" not in value
        ),"INVALID_EFFECTIVE_PREFIX")
    need(type(info["normalize"]) is bool and type(info["max_length"]) is int
         and 1<=info["max_length"]<=8192,"INVALID_PREPROCESSING")


def relpath(value):
    need(isinstance(value,str) and 0<len(value)<=220
         and "\\" not in value and ":" not in value and "\x00" not in value,"UNSAFE_RELATIVE_PATH")
    p=PurePosixPath(value)
    need(not p.is_absolute() and p.as_posix()==value
         and bool(p.parts) and all(part not in {".",".."} for part in p.parts),"UNSAFE_RELATIVE_PATH")
    return value


def file_list(parent,allowed_roles):
    entries=parent["files"]
    need(type(entries) is list and 0<len(entries)<=MAX_FILES,"BAD_FILE_COUNT")
    result={}
    size_total=0
    for entry in entries:
        shape(entry,("path","sha256","bytes","role"))
        path=relpath(entry["path"])
        digest=entry["sha256"]
        size=entry["bytes"]
        role=entry["role"]
        need(path not in result and isinstance(digest,str) and PIN.fullmatch(digest) is not None
             and type(size) is int and 0<size<=MAX_BYTES
             and isinstance(role,str) and role in allowed_roles,"INVALID_FILE_ENTRY")
        result[path]=(digest,size,role)
        size_total+=size
    need(size_total<=MAX_BYTES,"INPUT_BYTES_LIMIT")
    return result


def validate_contract(content):
    shape(content,("schema","attestations","model","index","freeze"))
    need(content["schema"]==SCHEMA,"UNSUPPORTED_MANIFEST_SCHEMA")
    a=content["attestations"]
    shape(a,("authorized_existing_files","disposable_index_copy","quiesced_snapshot","network_blocked_runner"))
    need(all(x is True for x in a.values()),"OPERATOR_ATTESTATION_MISSING")

    m=content["model"];i=content["index"];f=content["freeze"]
    shape(m,("repository","revision","preprocessing","files"))
    shape(i,("snapshot","collection","dimension","model_repository","model_revision","preprocessing","files"))
    shape(f,("bound_snapshot","files"))
    need(m["repository"]=="BAAI/bge-large-en-v1.5" and isinstance(m["revision"],str)
         and REV.fullmatch(m["revision"]) is not None,"MODEL_IDENTITY_UNKNOWN")
    preprocessing(m["preprocessing"])
    preprocessing(i["preprocessing"])
    need(token(i["snapshot"]) and i["collection"]=="oncoimmuno_rag_22"
         and type(i["dimension"]) is int and i["dimension"]==1024
         and i["model_repository"]==m["repository"] and i["model_revision"]==m["revision"]
         and i["preprocessing"]==m["preprocessing"],"INDEX_MODEL_RELATION_NOT_ATTESTED")
    need(f["bound_snapshot"]==i["snapshot"],"FREEZE_RELATION_NOT_ATTESTED")

    sets={
        "model":file_list(m,{"weight","tokenizer","configuration","other"}),
        "index":file_list(i,{"sqlite_header","segment","other"}),
        "freeze":file_list(f,{"source_inventory","questions","independent_reference"}),
    }
    need({p[2] for p in sets["model"].values()} >= {"weight","tokenizer","configuration"},
         "MODEL_FILE_ROLES_INCOMPLETE")
    db_files=[path for path,entry in sets["index"].items() if entry[2]=="sqlite_header"]
    need(db_files==["chroma.sqlite3"] and any(p[2]=="segment" for p in sets["index"].values()),
         "INDEX_FILE_ROLES_INCOMPLETE")
    needed={"source_inventory","questions","independent_reference"}
    need(len(sets["freeze"])==len(needed) and {p[2] for p in sets["freeze"].values()}==needed,
         "FREEZE_FILE_ROLES_INCOMPLETE")
    return sets


def canonical_roots(roots):
    chosen={}
    for key,path in roots.items():
        p=Path(path).absolute()
        need(p.resolve(strict=True)==p and p.is_dir() and not p.is_symlink(),
             "UNSAFE_INPUT_ROOT")
        chosen[key]=p
    for a,left in chosen.items():
        for b,right in chosen.items():
            if a!=b:
                need(not left.is_relative_to(right),"OVERLAPPING_INPUT_ROOTS")
    return chosen


def fail_walk(_):
    raise GateError("LOCAL_INPUT_UNAVAILABLE")


def collect(root,mode):
    result={}
    visited=0
    for origin,dirs,files,fd in os.fwalk(".",dir_fd=root,onerror=fail_walk,follow_symlinks=False):
        visited+=len(dirs)+len(files)
        need(visited<=MAX_FILES*2,"INVENTORY_SIZE_LIMIT")
        for is_dir,names in ((True,dirs),(False,files)):
            for name in names:
                if mode=="index":
                    need(not name.endswith(SIDECARS),"ACTIVE_OR_UNSAFE_SQLITE_SIDECAR")
                st=os.stat(name,dir_fd=fd,follow_symlinks=False)
                if is_dir:
                    need(stat.S_ISDIR(st.st_mode),"UNSAFE_INPUT_FILE")
                else:
                    need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,"UNSAFE_INPUT_FILE")
                    result[(PurePosixPath(origin)/name).as_posix()]=file_state(st)
    need(len(result)<=MAX_FILES,"INVENTORY_SIZE_LIMIT")
    return result


def hash_file(root, path, state, wanted):
    expected,size,role=wanted
    need(state[2]==size,"ARTIFACT_SIZE_MISMATCH")
    parts=PurePosixPath(path).parts
    with directory(root,parts[:-1]) as parent:
        fd=os.open(parts[-1],secure_flags() | os.O_NONBLOCK,dir_fd=parent)
    with os.fdopen(fd,"rb") as handle:
        need(file_state(os.fstat(handle.fileno()))==state,"ARTIFACT_CHANGED")
        already=0
        digest=sha256()
        while already<size:
            part=handle.read(min(CHUNK,size-already))
            need(bool(part),"ARTIFACT_CHANGED")
            if already==0 and role=="sqlite_header":
                need(part.startswith(b"SQLite format 3\x00"),"UNEXPECTED_INDEX_FILE_FORMAT")
            already+=len(part)
            digest.update(part)
        need(not handle.read(1) and file_state(os.fstat(handle.fileno()))==state,"ARTIFACT_CHANGED")
    need(digest.hexdigest()==expected,"ARTIFACT_DIGEST_MISMATCH")


def readiness(manifest_path, manifest_pin, roots):
    contract=validate_contract(manifest_data(manifest_path,manifest_pin))
    safe=canonical_roots(roots)
    with ExitStack() as stack:
        fds={scope:stack.enter_context(directory(root)) for scope,root in safe.items()}
        before={scope:collect(fd,scope) for scope,fd in fds.items()}
        for scope,files in contract.items():
            need(set(before[scope])==set(files),"ARTIFACT_INVENTORY_MISMATCH")
        for scope, files in contract.items():
            for path,expected in files.items():
                hash_file(fds[scope],path,before[scope][path],expected)
        need(all(before[scope]==collect(fd,scope) for scope,fd in fds.items()),"ARTIFACT_CHANGED")
    return {"status":"READY_FOR_FURTHER_CONTROLLED_SMOKE","checked_files":{k:len(v) for k,v in contract.items()},
            "did_not_open_sqlite_or_chroma":True,"did_not_run_embedding":True,
            "historical_equivalence_verified":False,"collection_contents_verified":False,
            "authorization_verified":False}


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, _):
        raise GateError("INVALID_ARGUMENTS")


def main(argv=None):
    try:
        p=PrivateArgumentParser(description=__doc__,allow_abbrev=False)
        for k in ("manifest","manifest-sha256","model-root","index-root","freeze-root"):
            p.add_argument("--"+k,required=True)
        args=p.parse_args(argv)
        data=readiness(args.manifest,args.manifest_sha256,
                       {"model":args.model_root,"index":args.index_root,"freeze":args.freeze_root})
        print(json.dumps(data,sort_keys=True))
        return 0
    except GateError as issue:
        code=str(issue)
    except (OSError,ValueError,RuntimeError,OverflowError):
        code="LOCAL_INPUT_UNAVAILABLE"
    print(json.dumps({"status":"BLOCKED","reason":code},sort_keys=True))
    return 2


if __name__=="__main__":
    raise SystemExit(main())

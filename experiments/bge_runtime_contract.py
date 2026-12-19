"""Synthetic-only retrieval runtime contract. Its user-facing CLI never runs BGE or Chroma."""

from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from importlib.metadata import version as installed_version
from math import isfinite, prod
import json
import os
from pathlib import Path
import re
import sys

from experiments import bge_local_readiness as ready


LOCK = {
    "chromadb":"0.6.3","llama-index-core":"0.14.23","llama-index-embeddings-huggingface":"0.7.0",
    "llama-index-vector-stores-chroma":"0.6.0","sentence-transformers":"5.6.1","transformers":"5.14.1",
    "huggingface-hub":"1.25.1","torch":"2.13.0","tokenizers":"0.22.2",
}
DIM = 1024
RAW_CAP = 25
TOP_K = 5
NAMESPACE = re.compile(r"net:\[[0-9]+\]")
NOT_ALLOWED = {".bin",".ckpt",".pkl",".pickle",".pt",".pth",".py",".pyc",".pyd",".so",".dll",".exe",".sh",".bat",".ps1"}
NATIVE_WIDTH = {"F64":8,"F32":4,"F16":2,"BF16":2,"I64":8,"I32":4,"I16":2,"I8":1,"U8":1,"BOOL":1}


@dataclass(frozen=True)
class LocalEmbeddingPlan:
    local_root: Path
    query_prefix: str
    document_prefix: str
    normalize: bool
    max_length: int
    local_files_only: bool = True
    trust_remote_code: bool = False
    use_safetensors: bool = True


@dataclass(frozen=True)
class DisposableIndexPlan:
    local_copy: Path
    collection: str
    migrations: str = "validate"
    anonymized_telemetry: bool = False
    allow_reset: bool = False


def observed_ci_isolation(known_host_namespace):
    """Observe trusted CI launch context. Not a portable sandbox authority."""
    try:
        private=os.readlink("/proc/self/ns/net")
        lines=Path("/proc/net/dev").read_text(encoding="ascii").splitlines()[2:]
        interfaces={line.split(":",1)[0].strip() for line in lines if ":" in line}
        return (os.name=="posix" and os.geteuid()!=0 and isinstance(known_host_namespace,str)
                and NAMESPACE.fullmatch(known_host_namespace) is not None
                and NAMESPACE.fullmatch(private) is not None and private!=known_host_namespace
                and interfaces=={"lo"})
    except (OSError,UnicodeError,AttributeError):
        return False


def check_lock(probe=installed_version):
    try:
        same=all(probe(name)==required for name,required in LOCK.items())
    except Exception:
        same=False
    ready.need(same,"PINNED_RUNTIME_VERSION_MISMATCH")


def check_distinct(original,duplicate):
    orig=Path(original).absolute()
    copy=Path(duplicate).absolute()
    ready.need(orig.resolve(strict=True)==orig and copy.resolve(strict=True)==copy
               and orig.is_dir() and copy.is_dir(),"DISPOSABLE_COPY_NOT_BOUND")
    ready.need(not orig.is_relative_to(copy) and not copy.is_relative_to(orig)
               and not os.path.samefile(orig,copy),"DISPOSABLE_COPY_NOT_BOUND")


def identity_stamps(roots):
    chosen=ready.canonical_roots(roots)
    with ExitStack() as stack:
        return {
            area:ready.collect(stack.enter_context(ready.directory(root)),area)
            for area,root in chosen.items()
        }


def safe_tensor_header(root,model_file,declared_bytes):
    parts=Path(model_file).parts
    with ready.directory(root) as root_fd, ready.directory(root_fd,parts[:-1]) as folder:
        fd=os.open(parts[-1],ready.secure_flags() | os.O_NONBLOCK,dir_fd=folder)
    with os.fdopen(fd,"rb") as stream:
        count=int.from_bytes(stream.read(8),"little")
        ready.need(1<=count<=1024*1024 and 8+count<declared_bytes,"INVALID_SAFETENSORS_HEADER")
        header=stream.read(count)
    try:
        directory=json.loads(header,object_pairs_hook=ready.unique_pairs)
    except (ValueError,UnicodeError,RecursionError):
        raise ready.GateError("INVALID_SAFETENSORS_HEADER") from None
    ready.need(isinstance(directory,dict),"INVALID_SAFETENSORS_HEADER")
    ranges=[]
    remaining=declared_bytes-8-count
    for name,value in directory.items():
        if name=="__metadata__":
            ready.need(type(value) is dict and all(type(k) is str and type(v) is str for k,v in value.items()),
                       "INVALID_SAFETENSORS_HEADER")
            continue
        ready.need(type(value) is dict and set(value)=={"dtype","shape","data_offsets"},
                   "INVALID_SAFETENSORS_HEADER")
        dtype=value["dtype"];shape=value["shape"];offsets=value["data_offsets"]
        ready.need(isinstance(dtype,str) and dtype in NATIVE_WIDTH and type(shape) is list and len(shape)<=32
                   and all(type(n) is int and 0<=n<=remaining for n in shape)
                   and type(offsets) is list and len(offsets)==2 and all(type(n) is int for n in offsets),
                   "INVALID_SAFETENSORS_HEADER")
        start,end=offsets
        ready.need(0<=start<=end<=remaining and end-start==prod(shape)*NATIVE_WIDTH[dtype],
                   "INVALID_SAFETENSORS_HEADER")
        ranges.append((start,end))
    ready.need(bool(ranges),"INVALID_SAFETENSORS_HEADER")
    offset=0
    for start,end in sorted(ranges):
        ready.need(start==offset,"INVALID_SAFETENSORS_HEADER")
        offset=end
    ready.need(offset==remaining,"INVALID_SAFETENSORS_HEADER")


def make_plans(roots,contract):
    model=contract["model"]
    for f in model["files"]:
        ending=Path(f["path"]).suffix.casefold()
        ready.need(ending not in NOT_ALLOWED,"UNSUPPORTED_MODEL_FILE")
        if f["role"]=="weight":
            ready.need(ending==".safetensors","UNSUPPORTED_MODEL_FILE")
            safe_tensor_header(roots["model"],f["path"],f["bytes"])
    pre=model["preprocessing"]
    embedding=LocalEmbeddingPlan(
        local_root=roots["model"],query_prefix=pre["effective_query_prefix"] or "",
        document_prefix=pre["effective_document_prefix"] or "",
        normalize=pre["normalize"],max_length=pre["max_length"],
    )
    opener=DisposableIndexPlan(local_copy=roots["index"],collection=contract["index"]["collection"])
    return embedding,opener


def fixture_callback(fn,*args,**kwargs):
    # These are trusted in-process fixture adapters, not a way to sandbox other
    # callbacks. We redact ordinary exceptions but cannot prevent arbitrary printing.
    try:
        return fn(*args,**kwargs)
    except Exception:
        raise ready.GateError("FIXTURE_ADAPTER_FAILED") from None


def embedding_vector(items):
    def finite(value):
        try:
            return type(value) in {int,float} and isfinite(value)
        except OverflowError:
            return False
    ready.need(type(items) in {tuple,list} and len(items)==DIM and all(finite(v) for v in items),
               "INVALID_QUERY_VECTOR")
    return items


def pool_member_ids(hits, snapshot):
    ids=[]
    for hit in hits:
        node=getattr(hit,"node",None)
        opaque=getattr(node,"node_id",None)
        metadata=getattr(node,"metadata",None)
        score=getattr(hit,"score",None)
        ready.need(isinstance(opaque,str) and bool(opaque.strip()) and len(opaque)<=200
                   and isinstance(metadata,dict) and metadata.get("scope_snapshot")==snapshot
                   and type(score) in {float,int},"INVALID_CANDIDATE_POOL")
        try:
            ready.need(isfinite(score),"INVALID_CANDIDATE_POOL")
        except OverflowError:
            raise ready.GateError("INVALID_CANDIDATE_POOL") from None
        ids.append(opaque)
    ready.need(len(set(ids))==len(ids),"INVALID_CANDIDATE_POOL")
    return ids


def fixture_payloads(hits, *, omit_annotation=False):
    """Private equality witness for the known simple fixture node shapes only."""
    by_id={}
    for hit in hits:
        node=hit.node
        labels=deepcopy(node.metadata)
        if omit_annotation:
            annotation=labels.pop("_rerank_score",None)
            try:
                ordinary=annotation is None or type(annotation) in {int,float} and isfinite(annotation)
            except OverflowError:
                ordinary=False
            # The pinned selector runs with canonical_file=None. Its two
            # output-only annotations must retain those exact disabled values.
            ordinary=ordinary and labels.pop("_canonical_routed",False) is False
            canonical_target=labels.pop("_canonical_target","")
            ready.need(ordinary and type(canonical_target) is str and canonical_target=="",
                       "PAIR_MUTATED_CANDIDATE_POOL")
        content=node.get_content()
        ready.need(isinstance(content,str),"INVALID_CANDIDATE_POOL")
        by_id[node.node_id]=(hit.score,labels,content,deepcopy(getattr(node,"text_resource",None)))
    return by_id


def run_synthetic_contract(*, manifest, pin, roots, original, known_host_namespace,
                           version_probe, existing_adapter, rerank_pair, queries, expected_count):
    """Test harness only. There is deliberately no built-in runtime adapter or fallback."""
    try:
        ready.need(observed_ci_isolation(known_host_namespace),"CI_ISOLATION_NOT_OBSERVED")
        check_lock(version_probe)
        check_distinct(original,roots["index"])
        ready.readiness(manifest,pin,roots)
        contract=ready.manifest_data(manifest,pin)
        before=identity_stamps(roots)
        roots=ready.canonical_roots(roots)
        embedding,opener=make_plans(roots,contract)
        expected={
            "collection":opener.collection,"count":expected_count,"dimension":DIM,
            "snapshot":contract["index"]["snapshot"],
        }
        ready.need(type(expected_count) is int and expected_count>0
                   and type(queries) is tuple and 0<len(queries)<=8
                   and all(isinstance(q,str) and 0<len(q)<=1024 for q in queries),
                   "INVALID_SYNTHETIC_PROBE")
        model=fixture_callback(existing_adapter.local_embedder,embedding)
        db=fixture_callback(existing_adapter.open_disposable,opener)
        details=fixture_callback(db.describe)
        ready.need(type(details) is dict and type(details.get("count")) is int
                   and type(details.get("dimension")) is int and details==expected,
                   "COLLECTION_CONTRACT_MISMATCH")
        seen=0
        selected={"off":0,"on":0}
        for q in queries:
            # Empty prefix is transmitted explicitly, not via a canonical BGE default.
            vector=embedding_vector(fixture_callback(
                model.encode_query,q,prefix=embedding.query_prefix,
                normalize=embedding.normalize,max_length=embedding.max_length
            ))
            raw=fixture_callback(db.retrieve,vector,cap=RAW_CAP,mode="mmr",
                                 vector_store_kwargs={"mmr_threshold":0.5})
            seen+=1
            ready.need(type(raw) in {list,tuple} and 0<len(raw)<=min(RAW_CAP,expected_count),
                       "INVALID_CANDIDATE_POOL")
            input_ids=pool_member_ids(raw,expected["snapshot"])
            before_payloads=fixture_payloads(raw)
            before_results=fixture_payloads(raw,omit_annotation=True)
            for name,on in (("off",False),("on",True)):
                # The actual ranker already copies before invoking its reranker.
                # This extra boundary is for the injected fixture callback itself.
                # It is not a sandbox for callbacks capturing external references.
                arm_input=deepcopy(raw)
                ordered,picked=fixture_callback(rerank_pair,arm_input,rerank_enabled=on)
                ready.need(type(ordered) is list and type(picked) is list and len(picked)<=TOP_K
                           and set(pool_member_ids(ordered,expected["snapshot"]))==set(input_ids)
                           and set(pool_member_ids(picked,expected["snapshot"])).issubset(input_ids)
                           and pool_member_ids(arm_input,expected["snapshot"])==input_ids
                           and pool_member_ids(raw,expected["snapshot"])==input_ids
                           and fixture_payloads(arm_input)==before_payloads
                           and fixture_payloads(raw)==before_payloads
                           and fixture_payloads(ordered,omit_annotation=True)==before_results
                           and all(payload==before_results[key] for key,payload in
                                   fixture_payloads(picked,omit_annotation=True).items()),
                           "PAIR_MUTATED_CANDIDATE_POOL")
                selected[name]+=len(picked)
        try:
            ready.readiness(manifest,pin,roots)
            ready.need(before==identity_stamps(roots),"POST_RUN_ARTIFACT_CHANGE")
        except Exception:
            raise ready.GateError("POST_RUN_ARTIFACT_CHANGE") from None
        return {"status":"SYNTHETIC_CONTRACT_PASSED","runtime_verified":False,
                "queries":len(queries),"retrieval_calls":seen,"selected_counts":selected}
    except ready.GateError as issue:
        return {"status":"BLOCKED","reason":str(issue)}
    except Exception:
        return {"status":"BLOCKED","reason":"SYNTHETIC_CONTRACT_FAILED"}


def main():
    # No CLI option can import third-party model/DB code or instantiate a real client.
    print(json.dumps({"status":"BLOCKED","reason":"REAL_RUNTIME_NOT_ENABLED"},sort_keys=True))
    return 2


if __name__=="__main__":
    raise SystemExit(main())

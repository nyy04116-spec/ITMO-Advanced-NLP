"""Small CPU-only sentence encoder. Only the explicit preparation command downloads."""
import hashlib
import os
from pathlib import Path
from functools import lru_cache

import httpx
import numpy as np

REV="751bff37182d3f1213fa05d7196b954e230abad9"
URL=f"https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/{REV}/"
FILES={"tokenizer.json":"da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
       "onnx/model_quantized.onnx":"afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1"}


def weights(download=False):
    default=Path(".models")/"mini"
    prepared=Path(__file__).resolve().parents[3]/"work"/"mini"
    base=Path(os.getenv("LAB3_MODEL_DIR",prepared if prepared.is_dir() else default))
    paths=[]
    for remote,expected in FILES.items():
        file=base/Path(remote).name
        if download and not file.exists():
            base.mkdir(parents=True,exist_ok=True)
            r=httpx.get(URL+remote,follow_redirects=True,timeout=180)
            r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest()!=expected:
                raise ValueError("Invalid model download")
            file.write_bytes(r.content)
        if not file.exists() or hashlib.sha256(file.read_bytes()).hexdigest()!=expected:
            raise RuntimeError(f"Missing or invalid {file.name}. Run python -m navigation.embedding")
        paths.append(str(file))
    return paths


@lru_cache(maxsize=1)
def encoder():
    from tokenizers import Tokenizer
    import onnxruntime as ort
    first,second=weights()
    tokenizer=Tokenizer.from_file(first)
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding()
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    return tokenizer,ort.InferenceSession(second,opts,providers=["CPUExecutionProvider"])


def embed(strings):
    tokenizer,session=encoder()
    output=[]
    for start in range(0,len(strings),16):
        group=tokenizer.encode_batch(strings[start:start+16])
        mask=np.array([x.attention_mask for x in group],np.int64)
        args={"input_ids":np.array([x.ids for x in group],np.int64),
              "token_type_ids":np.zeros_like(mask),"attention_mask":mask}
        hidden=session.run(None,args)[0]
        v=(hidden*mask[:,:,None]).sum(1)/mask.sum(1,keepdims=True)
        v=v/np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-12)
        if v.shape!=(len(group),384) or not np.isfinite(v).all():
            raise ValueError("Invalid embeddings")
        output.extend(v.tolist())
    return output


if __name__=="__main__":
    weights(download=True)
    print("Verified encoder dimensions:",len(embed(["checkpoint recovery"])[0]))

"""Synthetic opposing blocks, transverse load and calibrated photo overlay."""
from pathlib import Path
import json
import subprocess
import sys
from uuid import uuid4

from PIL import Image
import numpy as np
from history import Store
from references import prepare, compare, project, dump
from test_analysis import block


def create(root):
    s = Store(root)
    chat = str(uuid4())
    m = s.bind(chat)
    data = block()
    data["motion"] = {"b":dict(axis=[1,0,0], travelMm=10, seconds=2)}
    for i in range(2):
        data["instances"]["b"]["origin"][0] = 26 + 4*i
        s.save(m,i,"Load study","Move second block",b"fixture",json.dumps(data).encode())
    s.db.close()
    tool = [sys.executable,"backend/model.py","--store",root,"--model",m]
    def cli(*args):
        return subprocess.check_output([*tool,*args])
    load = root / "spec.json"
    dump(load, dict(fixedFaces=["left"],loadedFaces=["right"],youngMPa=2000,
                    poisson=.28,targetElements=300,forceN=[0,0,-20]))
    cli("analyze","stress","2","a",load,"--visual")
    scene = root / "scene.json"
    scene.write_bytes(cli("scene","2"))
    folder = root / "photos"
    for i in range(2):
        Image.new("RGB",(800,600),"#f3f4f6").save(root / f"ref{i}.png")
    prepare(sorted(root.glob("ref*.png")),folder)
    path = folder / "landmarks.json"
    manifest = json.loads(path.read_text())
    xyz = np.array([[x,y,z] for x in [0,50] for y in [0,4] for z in [0,5]],float)
    manifest["pointsMm"] = {str(i):p.tolist() for i,p in enumerate(xyz)}
    for v,angle in zip(manifest["views"].values(),[-.45,.45]):
        c = np.array([.4,angle,.15,-22,0,90,760])
        v["pixels"] = dict(zip(manifest["pointsMm"],project(xyz,c,v["size"]).tolist()))
    dump(path,manifest)
    compare(folder,scene,root/"fit")
    cli("show-photos","2",root/"fit/report.json")
    print(chat)


if __name__ == "__main__":
    create(Path(sys.argv[1]))

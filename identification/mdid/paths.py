"""所有资产路径的唯一出处。

模型、执行器参数和策略都随仓库走：脚本从任何工作目录启动都找得到它们，
拷走这个目录也不会断。想换成别的模型/策略，直接传命令行参数，不要改这里。
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

MODEL_DIR = ASSETS / "model"
SCENE_WALK = MODEL_DIR / "scene_walk.xml"
SCENE_WALK_BACKLASH = MODEL_DIR / "scene_walk_backlash.xml"

ACTUATOR_DIR = ASSETS / "actuator"
ACTUATOR_HD1910 = ACTUATOR_DIR / "1910_m6.json"

POLICY_DIR = ASSETS / "policy"
DEFAULT_POLICY = POLICY_DIR / "walk.onnx"

DATA = ROOT / "data"
OUT = ROOT / "out"

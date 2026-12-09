import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# servo-web 的模块（server / feetech / sim_bus / imu_bus / imu_bridge）
sys.path.insert(0, str(HERE.parent))
# imu200 独立工具（test_imu_bus 用它的 SimImu200）
sys.path.insert(0, str(HERE.parents[2] / "imu" / "imu200"))
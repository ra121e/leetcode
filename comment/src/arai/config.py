"""設定ファイルと環境変数の読み込み。"""

from pathlib import Path

import yaml
from dotenv import load_dotenv


def load_config(path: Path = Path("config.yaml")) -> dict:
    load_dotenv()
    with path.open(encoding="utf-8") as file:
        return yaml.safe_load(file)

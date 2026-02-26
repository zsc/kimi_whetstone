# kprobe

`kprobe` 是一个用于 `kimi` CLI 探测的常驻会话评测框架。

## 快速开始

```bash
python -m pip install -r requirements.txt
python kprobe.py run --config config/default.yaml --rounds 5 --out runs/demo --cmd "python examples/fake_kimi.py"
```

## 子命令

- `kprobe run`：多轮自动探索。
- `kprobe ask`：单次提问调试。
- `kprobe report <run_dir>`：汇总报告。

## 输出

- `runs/<id>/rounds.jsonl`：每轮完整结果。
- `runs/<id>/failures.jsonl`：失败样本。
- `runs/<id>/report.md`：运行汇总。
- `runs/<id>/config_resolved.yaml`：本次运行配置。

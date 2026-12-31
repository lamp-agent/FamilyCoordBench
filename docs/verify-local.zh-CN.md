# 在本地复核公开归档

准备好完整仓库和 Python 3.10 或更新版本，在仓库根目录运行以下命令。脚本只依赖标准库，默认复核 Forks 的 4 个项目。

```console
python -B verify_local.py
```

运行 `python -B verify_local.py --scope talk` 可复核 FamilyTalk。它会检查生成记录与盲读分组，重算 96 段对话的指标、区间和互动页面，并用独立的一项复核重算相同文本的判分上限。独立程序的重跑命令见[中文对话协议](talk.md)。

如需单独核验 FamilySim，运行 `python -B verify_local.py --scope sim`。它会重算两周内的决策与履约结果，逐日独立核对账目，再复核疲惫和休息规则拆分实验。交互练习可单独按[复现实验说明](sim.md)生成。

使用 `python -B verify_local.py --scope handoff` 可以单独检查周五交接实验。程序重建两段交接、每次询问和每位接手人的回执，独立核对 576 条轨迹，再比较汇总与离线页面。

运行 `python -B verify_local.py --scope timing` 可复核 144 个时限条件，执行可行性证明并独立核对 1,008 条轨迹。

如需连同早期阶段一起复核，使用 `--scope all`。脚本按顺序运行，每项都会显示进度。较长的模拟回放可能耗时较久。

```console
python -B verify_local.py --scope all
```

脚本使用当前 Python 解释器，在脚本所在目录逐项启动已有复核入口。所有检查都读取公开归档，不下载权重、不调用模型或网络，也不需要私有材料。默认只向终端输出进度，归档保持原样。

## 阅读结果

| 终端状态 | 含义 |
| --- | --- |
| `PASSED` | 相应复核命令正常通过 |
| `MISSING` | 缺少该项的入口文件，例如清单、收据或待复核的分析文件 |
| `FAILED` | 无法启动复核进程，或复核命令返回非零退出码。归档内部缺文件、内容变化或重算不一致均可能触发 |

遇到失败或缺失后，脚本会继续检查后续项目。**只有所选范围全部通过，退出码才为 0。** 任一复核失败或缺失返回 1。参数或 JSON 输出错误返回 2。

## 保存机器可读状态

将 `--json` 指向已有目录中的新文件。相对路径按启动命令时的工作目录解析。脚本拒绝覆盖文件，复核失败时也会保存各项状态。

```console
python -B verify_local.py --scope forks --json verification.json
```

JSON 包含范围 `scope`、是否全部通过 `ok` 和逐项列表 `checks`。每项仅有名称 `name`、状态 `status`、子进程退出码 `exit_code` 和耗时秒数 `elapsed_seconds`。未启动进程时退出码为 `null`。文件不包含绝对路径、模型输出或原始报错。

## 单独排查

汇总脚本不转发子进程日志。需要具体错误信息时，在仓库根目录单独运行下表中的对应命令。

| 默认项目 | 复核命令 |
| --- | --- |
| Forks 公开设计与合法动作审计 | `python -B -m fcb.forks.audit --verify results/forks-design-audit.json` |
| Forks 主结果 | `python -B -m fcb.forks verify results/forks` |
| Forks 仅看当前文本的规则求解器 | `python -B -m fcb.forks verify results/forks-screen` |
| 已获授权的私信改为可选转发后的事后重算 | `python -B -m fcb.forks.handoff results/forks --verify results/forks-handoff.json` |

`--scope all` 还运行以下复核。含 `NAME` 的命令要按右栏逐个替换。

| 复核命令 | 项目 |
| --- | --- |
| `python -B -m familycoordbench.timing verify results/timing` | 持有人离线和限时交接 |
| `python -B -m fcb.sim.handoff verify results/handoff` | 周五交接与临时退出 |
| `python -B -m fcb.talk verify results/talk` | 中文对话 |
| `python -B -m fcb.talk.diagnose results/talk --verify results/talk-diagnostics.json` | 同文异义分析 |
| `python -B -m fcb.sim verify results/sim14` | 两周仿真 |
| `python -B -m fcb.sim.effects results/sim14 --verify results/sim-effects.json` | 疲惫与休息规则 |
| `python -B -m fcb.arena verify results/arena90` | 90 天直接排程 |
| `python -B -m fcb.arena.alternatives results/arena90 --verify results/arena-alternatives.json` | 合规替代方案分析 |
| `python -B -m fcb.relay verify results/relay90` | Relay 主结果 |
| `python -B -m fcb.relay.cross --verify results/relay-cross.json` | Relay 交叉配对分析 |
| `python -B -m fcb.live verify results/NAME` | `stream90`、`stream-qwen30`、`stream-smol30` |
| `python -B -m fcb verify results/NAME` | `dev90`、`transfer90`、`stress90`、`model30`、`menu30` |

Relay 冷启动复核只检查已保存的测量与汇总。请使用以下离线函数。直接运行 `fcb.relay.coldcheck` 模块会加载模型并重新测量。

```console
python -B -c "from fcb.relay.coldcheck import verify; verify('results/relay-cold.json', 'results/relay90/evidence')"
```

## 复核的边界

通过表示各阶段已有复核器接受了对应的公开记录和重算结果。它不能证明模型身份、原始推理过程或代理当时实际看到的内容，也不保证重新运行模型会产生同一答案。全量范围仅覆盖以上公开、可离线复核的项目，未包含需要真实词表、模型权重或未公开资料的检查。

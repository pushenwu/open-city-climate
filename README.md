# open-city-climate

多源开放数据的**清洗与整理**流水线：把 Open-Meteo 的城市级逐日气象数据与
World Bank 的国家级年度指标抓下来，清洗、校验、融合，产出一套可直接用于分析的
数据集，并附带自动生成的数据字典与数据质量报告。

> A reproducible pipeline that fetches, cleans, validates and merges city-level
> daily weather (Open-Meteo / ERA5) with country-level annual indicators
> (World Bank), publishing tidy CSV tables plus an auto-generated data
> dictionary and data quality report.

> ### ⚠️ 当前发布范围：12 / 42 城市
>
> Open-Meteo 的免费额度按**数据量**计费，且同时有小时级（5000 单位）与
> **日级（10000 单位）** 两道闸。首次抓取在探测单请求上限时耗尽了当日额度，
> 因此当前 `data/processed/` 只包含首批次已缓存的 **12 个中国城市**
> （52,512 行逐日观测，2015-01-01 至 2026-12-24）。
>
> 配置里 42 个城市与 22 个国家都在，**待额度重置后重跑 `make build` 即可补全**——
> 原始响应已缓存，已完成的工作不会重复消耗额度。
>
> 这也意味着当前数据里**没有**夏令时偏差与极地哨兵值这两类标记（12 城均无夏令时、
> 无极地），它们要等补全后才出现。


---

## 为什么是这个项目

数据清洗的难点不在"处理数据"，而在**识别数据到底脏在哪**。本项目刻意挑选了两个
真实存在坑的开放数据源，并把每一个坑的处理方式写进代码、测试和文档：

| 脏点 | 来源 | 处理方式 |
| --- | --- | --- |
| 极夜/极昼时日出日落返回哨兵值 `T00:00` 而非 null | Open-Meteo | 识别并置空，打 `SUNRISE_SUNSET_SENTINEL` 标记 |
| API 用**固定** UTC 偏移，完全忽略夏令时 | Open-Meteo | 按 IANA 时区逐日重算真实偏移，差异行打 `DST_OFFSET_MISMATCH` |
| 请求坐标被吸附到 ERA5 网格中心 | Open-Meteo | 同时保留请求坐标与网格坐标，输出吸附距离 |
| 单坐标返回 dict、多坐标返回 list | Open-Meteo | 统一归一化为 list |
| 单请求数据量超限返回 HTTP 400 | Open-Meteo | 批次自动对半拆分重试 |
| 配额按**数据量**加权，不是按请求数 | Open-Meteo | 读取 `X-RateLimit-*` 头，耗尽时快速失败而非挂起 |
| 多国查询必须用 `;`，用 `,` 会报错 | World Bank | 固定使用 `;` |
| 指标被静默归档（`EN.ATM.CO2E.PC` 已删除） | World Bank | 识别错误响应并硬失败，不产出空列 |
| 缺失观测是"整行不存在"而非 null | World Bank | 物化完整网格，缺失变成显式 null + `is_missing` |
| 全空指标列在透视时被静默丢弃 | pandas | 用 `pivot` 而非 `pivot_table` |

**核心原则：只标记，不删改。** 越界值、矛盾值一律进 `qc_flags` 列，原始数值原样保留，
由使用方决定怎么处理。

---

## 数据来源

| 源 | 内容 | 许可 | 是否需要密钥 |
| --- | --- | --- | --- |
| [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) | ERA5 再分析逐日气象 | CC BY 4.0（非商业免费） | 否 |
| [World Bank Open Data API](https://datahelpdesk.worldbank.org/knowledgebase/topics/125589/api) | 国家级年度发展指标 | CC BY 4.0 | 否 |

覆盖 42 个城市 / 22 个国家，跨气候带与收入组，含极地（朗伊尔城）、高海拔（拉萨）、
半小时时区（孟买）、夏令时区（纽约、伦敦、悉尼）等边界样本。

---

## 快速开始

```bash
# 安装依赖
make install

# 抓取 → 清洗 → 融合 → 校验 → 产出
make build

# 离线单元测试（不联网）
make test
```

或直接用 Python：

```bash
PYTHONPATH=src python -m open_city_climate.cli          # 使用缓存
PYTHONPATH=src python -m open_city_climate.cli --force  # 忽略缓存重抓
```

原始响应会缓存在 `data/raw/`，所以**中断后重跑不会丢进度**，也不会重复消耗 API 配额。

---

## 产出

`data/processed/`：

| 文件 | 说明 |
| --- | --- |
| `weather_daily.csv.gz` | 逐日气象，主键 `city_id` + `date`（gzip 压缩，`pandas.read_csv` 可直接读） |
| `city_dim.csv` | 城市维度表，含请求坐标 / 网格坐标 / 吸附距离 / 固定 UTC 偏移 |
| `country_indicators.csv` | 国家指标长表，主键 `country_iso3` + `indicator_id` + `year` |
| `country_dim.csv` | 国家维度表（区域、收入组、首都） |
| `city_climate_annual.csv` | 年度聚合 + 跨国指标融合，分析就绪 |

> **规范化说明**：时区、网格坐标、API 固定偏移等**城市级**属性只存放在 `city_dim.csv`，
> 不在 18 万行的日表里重复——既符合范式，也让主表体积减少约 20%。
> 用 `weather_daily` 分析时按 `city_id` 关联即可。

`docs/`（每次构建自动重新生成）：

| 文件 | 说明 |
| --- | --- |
| `DATA_DICTIONARY.md` | 每张表每个字段的类型、缺失率、说明 |
| `QUALITY_REPORT.md` | 校验结果、QC 标记分布、夏令时/极地明细、已知局限 |

字段级说明见 [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md)。

---

## 数据质量校验

流水线内置三类校验，任何**阻断级**失败都会让构建失败（宁可不发布，也不发布主键损坏的数据）：

- **主键**：唯一性、非空、日期连续性
- **外键**：城市 ↔ 国家 ↔ 年度表的引用完整性
- **取值域与跨字段不变量**：`tmax ≥ tmin`、日照 ≤ 昼长、阵风 ≥ 风速、降水 ≥ 降雨等
- **完整度**：逐列缺失率、逐年覆盖率、指标缺失率

详见 [`docs/QUALITY_REPORT.md`](docs/QUALITY_REPORT.md)。

---

## 目录结构

```
open-city-climate/
├── config/
│   ├── cities.yaml          # 城市种子表（坐标、时区、备注）
│   └── indicators.yaml      # World Bank 指标清单（含合理区间）
├── src/open_city_climate/
│   ├── config.py            # 配置加载
│   ├── fetch.py             # HTTP 层：缓存 / 重试 / 限流 / 溯源清单
│   ├── source_open_meteo.py # 气象源（含自适应批次拆分）
│   ├── source_world_bank.py # World Bank 源
│   ├── clean_weather.py     # 气象清洗与 QC
│   ├── clean_indicators.py  # 指标清洗与网格物化
│   ├── merge.py             # 年度聚合与跨源融合
│   ├── quality.py           # 校验规则
│   ├── report.py            # 数据字典与质量报告生成
│   ├── wmo.py               # WMO 天气代码映射
│   └── cli.py               # 入口
├── tests/                   # 离线单元测试
├── data/raw/                # 原始响应缓存 + manifest.json（溯源）
├── data/processed/          # 产出 CSV
└── docs/                    # 自动生成的报告
```

### 溯源

每个落盘的原始响应都记录在 `data/raw/manifest.json`：完整 URL、参数、抓取时间、
SHA-256、字节数。任何一行发布数据都能回溯到产生它的那次请求。

---

## 已知局限

- **再分析数据，不是站点实测。** 数值来自 ERA5 再分析，适合跨城市比较与趋势分析，
  不适合站点级工程用途。
- **网格吸附。** Open-Meteo 采样的是 ERA5 网格中心（约 25 km），`coordinate_snap_km`
  报告了采样点与城市中心的距离；复杂地形城市（如拉萨）的海拔差异尤其明显。
- **夏令时偏移。** 如上所述，API 忽略夏令时，`DST_OFFSET_MISMATCH` 标记行的
  日出日落时间存在 1 小时偏差，跨夏令时切换点比较需注意。
- **尾部临时值。** ERA5 有约 5 天发布延迟，流水线把区间末端回退 5 天以避开临时值窗口。
- **指标滞后。** World Bank 指标滞后 1 年以上，最新气象年份的指标为 null 属正常。
- **不完整年份。** 区间首尾年份可能不足 365/366 天，`coverage_pct < 100`；年度总量类
  字段（如 `precipitation_total_mm`）未做覆盖率校正，只应在覆盖率一致的年份间比较。

---

## 许可

代码：MIT（见 [LICENSE](LICENSE)）。
数据：遵循各自上游许可（Open-Meteo CC BY 4.0，World Bank CC BY 4.0），使用时请署名。

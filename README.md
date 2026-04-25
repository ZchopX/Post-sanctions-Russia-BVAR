# Post-sanctions Russia BVAR

Это публичная версия репозитория с BVAR-моделью и готовыми результатами по анализу переноса валютного курса в России после санкционного шока.

## Что есть в репозитории

- `src/` — основной код модели и расчетной логики
- `Scripts/` — скрипты запуска основных этапов
- `config/` — файлы настроек
- `Data/` — исходные данные
- `artifacts/runs/2000-*` — сохраненные результаты по ключевым спецификациям

## Сохраненные результаты

- `artifacts/runs/2000-neer/`
- `artifacts/runs/2000-neer-brent/`
- `artifacts/runs/2000-usdrub-brent/`
- `artifacts/runs/2000-cnyrub-brent/`

## Как подготовить окружение

```bash
conda create -n ru_bvar python=3.12 -y
conda env update -n ru_bvar -f environment.yml --prune
```

## Основные команды

```bash
conda run -n ru_bvar python Scripts/check_tramoseats_backend.py
conda run -n ru_bvar python Scripts/run_phase2_data_layer.py --config config/settings.yaml --run-id phase2-gate
conda run -n ru_bvar python Scripts/run_phase3_baseline_bvar.py --config config/settings.yaml --run-id phase3-gate
conda run -n ru_bvar python Scripts/run_phase4_identification_irfs.py --config config/settings.yaml --run-id phase4-gate
conda run -n ru_bvar python Scripts/run_phase5_transition_window_selection.py --config config/settings.yaml --run-id phase5-gate
conda run -n ru_bvar python Scripts/run_phase6_erpt_engine.py --config config/settings.yaml --run-id phase6-gate
conda run -n ru_bvar python Scripts/run_phase7_persistence_estimation.py --config config/settings.yaml --run-id phase7-gate
conda run -n ru_bvar python Scripts/run_phase8_robustness_suite.py --config config/settings.yaml --run-id phase8-gate
conda run -n ru_bvar python Scripts/run_phase9_rolling_persistence_and_anchor_erpt.py --config config/settings.yaml --run-id phase9-gate
conda run -n ru_bvar python Scripts/run_phase10_final_report.py --config config/settings.yaml --run-id phase10-gate
```

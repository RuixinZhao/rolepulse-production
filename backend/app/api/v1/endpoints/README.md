# API Endpoint Centers

Endpoint modules are grouped by the nine product centers from the system design.

Python package names use ASCII identifiers so imports stay stable across Windows,
Linux, CI, and deployment environments.

```text
1. 数据采集与治理中心
   data_governance/
     ingestion.py
     tasks.py
     cleaning.py

2. 新岗位发现雷达
   emerging_role_radar/
     emerging_roles.py
     role_applications.py

3. 既有岗位能力演化中心
   role_evolution/
     jobs.py
     evolution.py

4. 岗位能力全景图谱
   panorama_graph/
     graph.py

5. 证据审计与幻觉防控中心
   evidence_audit/
     evidences.py
     reviews.py

6. 简历解析与人才画像中心
   talent_profile/
     resumes.py

7. 人岗匹配与差距诊断中心
   matching_diagnosis/
     matching.py
     enterprise.py

8. 职业成长与学习路径中心
   career_path/
     path_plans.py

9. 系统评测与运维管理中心
   evaluation_ops/
     dashboard.py
     evaluation.py
     system.py
     health.py
```

Keep public API paths registered in `app/api/v1/router.py`. Moving files inside
these centers should not change frontend-facing paths under `/api/v1`.

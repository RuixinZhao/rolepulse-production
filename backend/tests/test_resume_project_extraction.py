from app.services.talent_profile.profile_service import _contains_skill_term, _extract_projects


def test_extracts_complete_numbered_projects_from_project_section() -> None:
    lines = [
        "专业技能",
        "熟悉 C++、MySQL 和 Git。",
        "项目经验",
        "(1) 2022.03-2022.04 wms仓库管理系统开发 小组组长",
        "应用技术：C++、MySQL、Git、",
        "项目描述：为企业对库存的可见性，可管理从配送中心到商店货架的整个供应链履行运行。",
        "项目主体骨架基于 Spring Cloud Alibaba 生态体系，使用 MySQL 进行数据持久化管理。",
        "主要工作：1、完成 C++ 微服务中退货管理的开发，对 MySQL 数据库进行数据管理；",
        "2、担任小组组长，发布每日开发任务，协调组员工作，使用 Git 管理组员开发分支；",
        "3、使用 ApiPost 测试接口，并与前端联调。",
        "(2) 2021.11-2022.01 Epoll 复用多线程 HTTP 服务器 开发者",
        "应用技术：Linux、C++、Socket、TCP、Epoll",
        "项目描述：使用 IO 多路转接中 Epoll 技术，该 HTTP 服务器并发处理客户端对静态资源的请求。",
        "主要工作：1、利用 IO 复用技术 Epoll 与线程池实现多线程的 Reactor 高并发模型；",
        "2、有限状态机解析 HTTP 对静态资源的 get 请求，并将文件映射至内存提高文件的访问速度；",
        "奖项荣誉及证书",
    ]

    projects = _extract_projects(lines)

    assert len(projects) == 2
    first, second = projects
    assert first["name"] == "wms仓库管理系统开发"
    assert first["role"] == "小组组长"
    assert first["start_date"] == "2022-03"
    assert first["end_date"] == "2022-04"
    assert first["technologies"] == ["C++", "MySQL", "Git"]
    assert first["description"] == (
        "为企业对库存的可见性，可管理从配送中心到商店货架的整个供应链履行运行。 "
        "项目主体骨架基于 Spring Cloud Alibaba 生态体系，使用 MySQL 进行数据持久化管理。"
    )
    assert first["responsibilities"] == [
        "完成 C++ 微服务中退货管理的开发，对 MySQL 数据库进行数据管理；",
        "担任小组组长，发布每日开发任务，协调组员工作，使用 Git 管理组员开发分支；",
        "使用 ApiPost 测试接口，并与前端联调。",
    ]
    assert first["candidate"] is False
    assert first["source_location"] == {"line": 4, "end_line": 10}
    assert second["name"] == "Epoll 复用多线程 HTTP 服务器"
    assert second["role"] == "开发者"
    assert second["responsibilities"][1].startswith("有限状态机解析 HTTP")


def test_does_not_turn_skill_lines_into_projects_without_a_project_section() -> None:
    assert _extract_projects(["熟悉项目管理系统与 MySQL 数据库", "完成模型训练"]) == []


def test_numbered_main_work_does_not_extend_project_description() -> None:
    projects = _extract_projects([
        "项目经历",
        "2024-01 - 2024-03 订单服务 后端开发工程师",
        "项目描述：负责订单状态流转与异常恢复。",
        "主要工作 1：实现订单状态机。",
        "主要工作 2：补齐异常重试。",
        "教育经历",
    ])

    assert projects[0]["description"] == "负责订单状态流转与异常恢复。"
    assert projects[0]["responsibilities"] == ["实现订单状态机。", "补齐异常重试。"]


def test_separates_compound_backend_and_independent_project_roles() -> None:
    projects = _extract_projects([
        "项目经历",
        "2024-01 - 2024-03 设备接入平台 后端核心开发",
        "应用技术：C++、Redis",
        "2024-04 - 2024-06 RPC 框架 独立开发",
        "应用技术：C++、Protobuf",
        "教育经历",
    ])

    assert [(project["name"], project["role"]) for project in projects] == [
        ("设备接入平台", "后端核心开发"),
        ("RPC 框架", "独立开发"),
    ]


def test_skill_token_matching_does_not_match_a_short_name_inside_another_skill() -> None:
    assert _contains_skill_term("熟悉 Epoll 和 C++17", "Epoll")
    assert _contains_skill_term("熟悉 Epoll 和 C++17", "C++")
    assert not _contains_skill_term("熟悉 Epoll", "PE")


def test_split_project_title_metadata_and_undated_record_keep_evidence() -> None:
    projects = _extract_projects([
        "项目经历", "1. 设备消息平台", "项目角色：平台开发 2024-02 - 至今",
        "技术栈：MQTT、Python", "项目描述：接收和分发设备消息。",
        "结合MQTT完成消息重试。", "2. 发布工具", "项目角色：独立开发",
        "技术栈：Go", "项目描述：简化发布步骤。", "校园与开源实践",
        "2020-01 - 2020-06 技术社团 负责人",
    ])
    assert len(projects) == 2
    first, second = projects
    assert (first["name"], first["role"], first["start_date"], first["end_date"]) == (
        "设备消息平台", "平台开发", "2024-02", "至今")
    assert first["description"] == "接收和分发设备消息。"
    assert first["responsibilities"] == ["结合MQTT完成消息重试。"]
    assert first["source_location"] == {"line": 2, "end_line": 6}
    assert second["start_date"] is None and second["end_date"] is None
    assert "项目角色：独立开发" in second["evidence"]


def test_numbered_work_items_do_not_become_separate_project_headers() -> None:
    projects = _extract_projects([
        "项目经验", "2024-01 - 2024-03 服务开发 后端开发",
        "主要工作：", "1. 实现消息重试", "2. 补充测试", "技术栈：Python",
    ])
    assert len(projects) == 1
    assert projects[0]["name"] == "服务开发"

# RolePulse · Docker 快速体验

通过独立的 PostgreSQL、Neo4j、后端与前端容器启动演示环境，适合产品评审和团队协作。需要 Docker Desktop 与 Compose v2；首次构建需要联网下载镜像和依赖。

## 启动

在仓库根目录执行：

```bash
sh quickstart/scripts/start_quickstart.sh
```

启动脚本可复用本机 `backend/.env` 中的星火配置。也可直接运行 Compose，所需模型凭据由当前环境提供：

```bash
docker compose --env-file quickstart/.env.quickstart -f quickstart/docker-compose.quickstart.yml up -d --build
```

| 服务 | 地址 |
|---|---|
| 产品首页 | <http://localhost:55173> |
| API 健康检查 | <http://localhost:55172/api/v1/health> |
| Neo4j Browser | <http://localhost:57474> |

## 验证与停止

```bash
sh quickstart/scripts/verify_quickstart.sh
sh quickstart/scripts/stop_quickstart.sh
```

停止服务保留数据卷。演示账号、数据恢复与重置方法见 [完整安装指南](quickstart/README.md#演示账号)。默认账号仅供本地演示，公开部署前须替换密码与认证密钥。

## 交付与分发

```bash
python quickstart/scripts/create_quickstart_archive.py
```

源码与快照压缩包生成在 `docker-packages/`，不纳入 Git 源码历史。经验证的版本可作为 [Release 附件](https://github.com/RuixinZhao/jobgraph-kg/releases) 分发；源码包不包含预构建镜像，因此不等于离线安装包。

[返回项目首页](README.md) · [完整安装指南](quickstart/README.md) · [协作规范](CONTRIBUTING.md)

# Docker 快速安装压缩包

运行以下命令生成带源码和数据快照的 Docker 快速安装压缩包：

```bash
python quickstart/scripts/create_quickstart_archive.py
```

生成文件位于 `docker-packages/`。压缩包属于发布产物，验证后上传到对应的 GitHub Release；不要放进普通源码 PR。仓库只保留生成脚本和发布说明。

启动方式见仓库根目录的 `QUICKSTART_DOCKER.md`、`quickstart/README.md` 或 `系统部署说明.md`。

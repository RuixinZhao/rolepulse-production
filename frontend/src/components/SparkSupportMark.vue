<script setup lang="ts">
// Lossless conversion of the product icon from https://xinghuo.xfyun.cn/spark-icon.ico.
import sparkMark from '@/assets/images/iflytek-spark.png'
</script>

<template>
  <span
    class="spark-support"
    title="系统已适配讯飞星火大模型"
  >
    <img
      :src="sparkMark"
      alt=""
      width="16"
      height="16"
    >
    <span>支持讯飞星火 Spark</span>
  </span>
</template>

<style scoped>
.spark-support {
  display: inline-flex;
  align-items: center;
  gap: 0.35em;
  vertical-align: middle;
  color: inherit;
  white-space: nowrap;
}

.spark-support img {
  flex: none;
}
</style>

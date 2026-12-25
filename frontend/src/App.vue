<template>
  <div class="shell">
    <header class="topbar">
      <strong class="brand">校园学习生活信息问答系统</strong>
      <nav class="nav">
        <RouterLink to="/portal">公开浏览</RouterLink>
        <RouterLink to="/chat">智能问答</RouterLink>
        <RouterLink to="/organizer">活动发布</RouterLink>
        <RouterLink to="/admin">审核治理</RouterLink>
      </nav>
    </header>
    <main class="content">
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.shell {
  font-family: system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  max-width: 960px;
  margin: 0 auto;
  padding: 16px;
}
.topbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid #d0d7de;
  padding-bottom: 12px;
  margin-bottom: 20px;
}
.nav {
  display: flex;
  gap: 16px;
}
.nav a {
  text-decoration: none;
  color: #1f2328;
}
.nav a.router-link-active {
  font-weight: 600;
  color: #0969da;
}
</style>

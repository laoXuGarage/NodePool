<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { login } from '../api'
import { isDark, toggleTheme } from '../theme'

const router = useRouter()
const password = ref('')
const loading = ref(false)

async function submit() {
  if (!password.value) return
  loading.value = true
  try {
    await login(password.value)
    ElMessage.success('登录成功')
    router.replace('/dashboard')
  } catch (err) {
    ElMessage.error(err.message || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-wrap">
    <button type="button" class="login-theme" :title="isDark ? '切换浅色' : '切换深色'"
            :aria-label="isDark ? '切换浅色主题' : '切换深色主题'" @click="toggleTheme">
      <el-icon><component :is="isDark ? 'Sunny' : 'Moon'" /></el-icon>
    </button>
    <div class="login-card">
      <div class="logo-line">
        <div class="logo">NP</div>
        <div>
          <div class="name">NodePool</div>
          <div class="sub">多机场缓存池 · 统一订阅</div>
        </div>
      </div>
      <el-form @submit.prevent="submit">
        <el-form-item>
          <el-input v-model="password" type="password" size="large" placeholder="管理密码"
                    show-password @keyup.enter="submit" autofocus />
        </el-form-item>
        <el-button type="primary" size="large" class="login-submit" :loading="loading" @click="submit">
          进入控制台
        </el-button>
      </el-form>
      <div class="hint">首次部署密码由环境变量 NODEPOOL_ADMIN_PASSWORD 指定，默认 nodepool。</div>
    </div>
  </div>
</template>

<style scoped>
.login-wrap {
  position: relative;
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background:
    radial-gradient(760px 520px at 12% -12%, rgba(227, 165, 27, .22), transparent 62%),
    radial-gradient(820px 560px at 92% 8%, rgba(47, 74, 71, .22), transparent 64%),
    linear-gradient(180deg, #eaf3f4 0%, #dce9eb 100%);
  overflow: hidden;
}
:root[data-theme="dark"] .login-wrap {
  background:
    radial-gradient(760px 520px at 12% -12%, rgba(233, 179, 44, .13), transparent 62%),
    radial-gradient(820px 560px at 92% 8%, rgba(47, 100, 90, .22), transparent 64%),
    linear-gradient(180deg, #10221f 0%, #0a1715 100%);
}
.login-wrap::before, .login-wrap::after {
  content: ""; position: absolute; border-radius: 50%; pointer-events: none;
}
.login-wrap::before {
  width: 520px; height: 520px; left: -170px; bottom: -230px;
  border: 1px solid rgba(47, 74, 71, .14);
  background: radial-gradient(circle at 40% 40%, rgba(227, 165, 27, .10), transparent 66%);
  animation: loginFloat 18s ease-in-out infinite;
}
.login-wrap::after {
  width: 340px; height: 340px; right: -110px; top: -140px;
  border: 1px solid rgba(47, 74, 71, .13);
  animation: loginFloat 22s ease-in-out infinite reverse;
}
@keyframes loginFloat { 0%, 100% { transform: translate(0, 0); } 50% { transform: translate(18px, -14px); } }

.login-theme {
  position: absolute; top: 24px; right: 26px; z-index: 2;
  display: inline-flex; align-items: center; justify-content: center;
  width: 38px; height: 38px; border: 1px solid rgba(47, 74, 71, .16);
  border-radius: 12px; background: rgba(255, 255, 255, .7); color: #2f4a47;
  cursor: pointer; font-size: 17px;
  -webkit-backdrop-filter: blur(14px); backdrop-filter: blur(14px);
  transition: transform .2s ease, background .2s ease;
}
.login-theme:hover { transform: translateY(-2px); background: #fff; }
:root[data-theme="dark"] .login-theme {
  background: rgba(24, 40, 37, .78); color: #e9b32c; border-color: rgba(255, 255, 255, .14);
}

.login-card {
  position: relative; z-index: 1;
  width: 392px;
  background: rgba(255, 255, 255, .78);
  border: 1px solid rgba(255, 255, 255, .8);
  border-radius: 28px;
  padding: 38px 34px 28px;
  box-shadow: 0 1px 0 rgba(255, 255, 255, .8) inset, 0 30px 80px -26px rgba(18, 45, 41, .4);
  -webkit-backdrop-filter: saturate(180%) blur(24px);
  backdrop-filter: saturate(180%) blur(24px);
  color: #223a38;
  animation: loginIn .7s cubic-bezier(.22, .61, .36, 1) both;
}
:root[data-theme="dark"] .login-card {
  background: rgba(24, 40, 37, .82);
  border-color: rgba(255, 255, 255, .10);
  box-shadow: 0 1px 0 rgba(255, 255, 255, .06) inset, 0 30px 80px -26px rgba(0, 0, 0, .8);
  color: #e8f2ef;
}
@keyframes loginIn { from { opacity: 0; transform: translateY(20px) scale(.985); } to { opacity: 1; transform: none; } }

.logo-line { display: flex; gap: 14px; align-items: center; margin-bottom: 30px; }
.logo {
  width: 50px; height: 50px; border-radius: 15px;
  background: linear-gradient(145deg, #e9b52c, #cf9210);
  color: #2a2410; font-size: 16px; font-weight: 800; letter-spacing: -.04em;
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 10px 24px -8px rgba(227, 165, 27, .6), inset 0 1px 0 rgba(255, 255, 255, .35);
}
.name { font-size: 24px; line-height: 1.15; font-weight: 750; letter-spacing: -.035em; }
.sub { font-size: 12.5px; color: #7d918e; margin-top: 4px; }
:root[data-theme="dark"] .sub { color: #8fa9a4; }
.login-submit { width: 100%; height: 44px; font-size: 14px; letter-spacing: .02em; }
.hint {
  font-size: 11.5px; color: #8a9a9a; margin-top: 22px; line-height: 1.7;
  padding-top: 17px; border-top: 1px solid rgba(47, 74, 71, .10);
}
:root[data-theme="dark"] .hint { color: #6f8a85; border-top-color: rgba(255, 255, 255, .10); }
@media (max-width: 768px) {
  .login-wrap { padding: 18px; align-items: center; }
  .login-card { width: 100%; max-width: 392px; padding: 30px 22px 22px; border-radius: 24px; }
  .logo { width: 46px; height: 46px; border-radius: 13px; }
  .name { font-size: 21px; }
  .logo-line { margin-bottom: 25px; }
  .login-theme { top: 16px; right: 16px; }
}
@media (prefers-reduced-motion: reduce) {
  .login-card, .login-wrap::before, .login-wrap::after { animation: none !important; }
}
</style>

<template>
  <div class="page-container login-page">
    <van-nav-bar title="注册" left-text="返回" left-arrow @click-left="$router.back()" />

    <div class="card" style="margin-top: 16px">
      <van-field
        v-model="username"
        label="用户名"
        placeholder="请输入用户名"
      />
      <van-field
        v-model="password"
        type="password"
        label="密码"
        placeholder="请输入密码"
      />
      <van-field
        v-model="confirmPassword"
        type="password"
        label="确认密码"
        placeholder="请再次输入密码"
      />

      <van-button
        type="primary"
        block
        round
        :loading="loading"
        class="common-button primary-button"
        style="margin-top: 20px"
        @click="handleRegister"
      >
        注册
      </van-button>

      <div class="login-links">
        <span @click="$router.push('/login')">已有账号？去登录</span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onUnmounted } from 'vue'
import { useRouter, onBeforeRouteLeave } from 'vue-router'
import { showToast } from 'vant'
import { createRequestScope, isCancellation } from '../utils/authSession.js'
import { requestJson } from '../utils/request.js'

const router = useRouter()
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const loading = ref(false)
const registerScope = createRequestScope()
onBeforeRouteLeave(() => registerScope.cancel())
onUnmounted(() => registerScope.dispose())

async function handleRegister() {
  if (loading.value) return
  if (!username.value || !password.value) { showToast('请填写用户名和密码'); return }
  if (password.value !== confirmPassword.value) { showToast('两次密码不一致'); return }
  const operation = registerScope.start()
  loading.value = true
  try {
    await requestJson('/auth/register', {
      method: 'POST', auth: false, body: JSON.stringify({ username: username.value, password: password.value }), signal: operation.signal
    })
    if (!operation.isCurrent()) return
    showToast('注册成功')
    router.push('/login')
  } catch (error) {
    if (operation.isCurrent() && !isCancellation(error)) showToast(error.message || '注册失败')
  } finally {
    if (operation.isCurrent()) loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  padding: 0 16px;
}

.login-links {
  text-align: center;
  margin-top: 16px;
  font-size: 14px;
  color: #1989fa;
  cursor: pointer;
}
</style>

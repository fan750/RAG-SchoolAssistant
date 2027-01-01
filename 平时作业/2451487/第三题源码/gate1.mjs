import { Context } from '@deepseek-ai/cordis'
const ctx = new Context()
await ctx.plugin({ name: 'hello', apply() { console.log('hello from my first plugin | 学号:2451487 | 姓名:庄子懿') } })

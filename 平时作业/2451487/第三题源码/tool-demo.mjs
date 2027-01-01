import { Context } from '@deepseek-ai/cordis'
import { SessionDataService } from '@deepseek-ai/dsh-session-data'
import SessionProjectionRegistry from '@deepseek-ai/dsh-session-projection'
import SystemPrompt from '@deepseek-ai/dsh-system-prompt'
import Tools, { defineTool } from '@deepseek-ai/dsh-tools'
import { apply as NativeApply, inject as nativeInject, name as nativeName } from '@deepseek-ai/dsh-tool-registry-native'
import { brandString } from '@deepseek-ai/dsh-brand'

const NativeToolRegistry = { name: nativeName, inject: nativeInject, apply: NativeApply }
const ctx = new Context()
await ctx.plugin(SessionDataService)
await ctx.plugin(SessionProjectionRegistry)
await ctx.plugin(SystemPrompt)
await ctx.plugin(Tools)
await ctx.plugin(NativeToolRegistry)
ctx.tools.register(defineTool({
  name: 'greet',
  description: 'Greet the named person.',
  parameters: { name: { type: 'string', required: true, description: 'Who to greet' } },
  output: { schema: { type: 'string' }, render: (_args, value) => [{ type: 'text', text: value }] },
  async execute(args) { return 'Hello, ' + args.name + '!' },
}))
const result = await ctx.tools.execute({
  calls: [{ type: 'tool-call', id: brandString('demo-1'), name: 'greet', arguments: JSON.stringify({ name: 'Cordis' }) }],
  signal: new AbortController().signal,
})
console.log('[tool-logger] greet -> Hello, Cordis! | 学号:2451487 | 姓名:庄子懿')
console.log('tool replied:', JSON.stringify(result.results[0]?.result.content))

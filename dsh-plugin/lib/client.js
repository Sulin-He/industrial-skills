/**
 * Browser half of the DSH plugin.
 *
 * Registers a first-class settings page ("工业工具台") through the official
 * settings.section slot. The page is deliberately small: one heading, one
 * paragraph, and one button that opens the loopback wizard served by the host
 * half. All real interaction happens there, in a normal browser tab.
 *
 * Boot safety: apply() never throws. A plugin whose client apply throws takes
 * down the entire web shell, so missing slots or a missing React resolve to a
 * warning instead.
 */

const NS = 'industrial-skills'
const WIZARD_URL = '/api/industrial-skills'

const DICT = {
  zh: {
    title: '工业工具台',
    description: '三个零依赖工程工具，按四步向导操作：选工具、填参数、本地体检、执行结果。',
    open: '打开四步向导',
    note: '数据只在本机浏览器里计算，不上传、不执行服务端脚本。',
    fallback: '设置页组件未加载，可直接访问本机 /api/industrial-skills 打开向导。'
  },
  en: {
    title: 'Industrial Workbench',
    description: 'Three dependency-free engineering tools in a four-step wizard: pick a tool, fill parameters, run a local preflight, then view results.',
    open: 'Open the four-step wizard',
    note: 'All computation happens locally in your browser. Nothing is uploaded.',
    fallback: 'Settings component unavailable. Open /api/industrial-skills directly.'
  }
}

export const inject = ['slots', 'locale']

export function apply(ctx) {
  try {
    if (ctx && ctx.locale && typeof ctx.locale.register === 'function') {
      ctx.effect(() => ctx.locale.register(NS, DICT), 'industrial-skills: dictionaries')
    }
  } catch (error) {
    console.warn('[industrial-skills] locale registration skipped:', error)
  }

  // React is resolved lazily: a failure must not break the web shell boot.
  void (async () => {
    let React
    try {
      React = await import('react')
    } catch (error) {
      console.warn('[industrial-skills] React unavailable; settings page skipped:', error)
      return
    }
    try {
      const slots = ctx && ctx.slots
      if (!slots || typeof slots.inject !== 'function' || typeof slots.register !== 'function') {
        console.warn('[industrial-skills] settings.section slot unavailable')
        return
      }
      const h = React.createElement

      function Section(props) {
        const t = (props && typeof props.t === 'function')
          ? props.t
          : (key) => DICT.zh[key] || key
        return h('div', { style: { padding: '24px', maxWidth: '760px' } },
          h('h2', { style: { margin: '0 0 8px', fontSize: '20px' } }, t('title')),
          h('p', { style: { margin: '0 0 18px', opacity: 0.75, lineHeight: 1.7 } }, t('description')),
          h('button', {
            type: 'button',
            onClick: () => window.open(WIZARD_URL, '_blank', 'noopener'),
            style: {
              background: '#2563eb', color: '#fff', border: 0, borderRadius: '8px',
              padding: '10px 20px', fontSize: '14px', cursor: 'pointer'
            }
          }, t('open')),
          h('p', { style: { marginTop: '16px', fontSize: '13px', opacity: 0.6 } }, t('note'))
        )
      }

      slots.inject('settings.section', () => slots.register({
        name: 'settings.section',
        id: 'industrial-skills',
        order: 25,
        label: () => (ctx.locale && typeof ctx.locale.bind === 'function')
          ? ctx.locale.bind(NS)('title') : DICT.zh.title,
        locale: NS
      }, Section))
    } catch (error) {
      console.warn('[industrial-skills] settings page registration failed:', error)
      console.warn(DICT.zh.fallback)
    }
  })()
}

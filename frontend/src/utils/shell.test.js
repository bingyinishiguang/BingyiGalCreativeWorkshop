import { describe, it, expect }from 'vitest'
import { isDesktopShell }from './shell.js'

describe('isDesktopShell', () => {
  it('?shell=desktop是桌面壳', () => {
    expect(isDesktopShell('?shell=desktop')).toBe(true)
    expect(isDesktopShell('?shell=desktop&x=1')).toBe(true)
  })

  it('没有参数、别的参数都不是桌面壳', () => {
    expect(isDesktopShell('')).toBe(false)
    expect(isDesktopShell('?shell=browser')).toBe(false)
    expect(isDesktopShell('?x=1')).toBe(false)
  })

  it('坏输入也不炸', () => {
    expect(isDesktopShell(null)).toBe(false)
    expect(isDesktopShell(undefined)).toBe(false)
  })
})

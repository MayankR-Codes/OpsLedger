// A stable message key keeps the mark mounted. Restored outcomes skip animation.
import type { Stamp } from './types'
export function ResultStamp({word}: {word: Stamp}) {
  return <span className={'stamp ' + word}>{word}</span>
}

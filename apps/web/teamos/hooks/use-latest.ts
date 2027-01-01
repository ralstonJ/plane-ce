/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useRef } from "react";

/**
 * What the newest render had, for an effect or a listener that must not run again when it changes. React's own
 * useEffectEvent is for this, but React 19.2 never refreshes it in a component under MobX's observer(), as
 * Plane's are: it keeps what the first render had. Call it before the effects that read it.
 */
export function useLatest<T>(value: T) {
  const latest = useRef(value);
  useEffect(() => {
    latest.current = value;
  });
  return latest;
}

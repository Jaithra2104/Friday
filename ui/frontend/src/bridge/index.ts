import { MockFridayBridge } from "./MockBridge";
import { QtBridge, isQtWebChannelAvailable } from "./QtBridge";
import type { FridayBridge } from "./types";

let singletonBridge: FridayBridge | null = null;

export function getFridayBridge(): FridayBridge {
  if (singletonBridge) return singletonBridge;

  const mock = new MockFridayBridge();
  if (isQtWebChannelAvailable()) {
    singletonBridge = new QtBridge(mock);
  } else {
    singletonBridge = mock;
  }
  return singletonBridge;
}

export type { FridayBridge } from "./types";

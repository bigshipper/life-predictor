/// <reference types="@raycast/api">

/* 🚧 🚧 🚧
 * This file is auto-generated from the extension's manifest.
 * Do not modify manually. Instead, update the `package.json` file.
 * 🚧 🚧 🚧 */

/* eslint-disable @typescript-eslint/ban-types */

type ExtensionPreferences = {}

/** Preferences accessible in all the extension's commands */
declare type Preferences = ExtensionPreferences

declare namespace Preferences {
  /** Preferences accessible in the `whos-likely-next` command */
  export type WhosLikelyNext = ExtensionPreferences & {}
  /** Preferences accessible in the `forecast-contact` command */
  export type ForecastContact = ExtensionPreferences & {}
  /** Preferences accessible in the `predict-next-message` command */
  export type PredictNextMessage = ExtensionPreferences & {}
}

declare namespace Arguments {
  /** Arguments passed to the `whos-likely-next` command */
  export type WhosLikelyNext = {}
  /** Arguments passed to the `forecast-contact` command */
  export type ForecastContact = {}
  /** Arguments passed to the `predict-next-message` command */
  export type PredictNextMessage = {}
}


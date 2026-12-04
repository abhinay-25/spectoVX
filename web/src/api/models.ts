import type { components } from './types'

type Sch = components['schemas']
export type CausalGraph = Sch['CausalGraph']
export type Edge = Sch['Edge']
export type GraphNode = Sch['Node']
export type GraphRevision = Sch['GraphRevision']
export type WhatIfResult = Sch['WhatIfResult']
export type Band = Sch['Band']
export type Recommendation = Sch['Recommendation']
export type InterventionOption = Sch['InterventionOption']
export type BaselineResult = Sch['BaselineResult']
export type VerifyResult = Sch['VerifyResult']
export type Scoreboard = Sch['Scoreboard']
export type ResultsBundle = Sch['ResultsBundle']
export type SystemSummary = Sch['SystemSummary']
export type ScenarioSummary = Sch['ScenarioSummary']
export type TickEvent = Sch['TickEvent']
export type RiskEvent = Sch['RiskEvent']
export type JobEvent = Sch['JobEvent']
export type ApiErrorBody = Sch['ErrorBody']
export type TruthScore = Sch['TruthScore']
export type PlaygroundCreated = Sch['PlaygroundCreated']
export type UploadResult = Sch['UploadResult']
export type FaultOption = Sch['FaultOption']
export type DownstreamEffect = Sch['DownstreamEffect']
export type LeverEffect = Sch['LeverEffect']

export type StreamEvent =
  | { event: 'tick'; data: TickEvent }
  | { event: 'risk'; data: RiskEvent }
  | { event: 'graph'; data: CausalGraph }
  | { event: 'job'; data: JobEvent }

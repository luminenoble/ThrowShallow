// 引用后端生成的契约类型（packages/contracts）。手写的 ./types.ts 与之对齐，
// 后续可逐步迁移到直接消费这些生成类型，实现前后端强一致。
import type { components } from '@reviewagent/contracts';

export type ContractSchemas = components['schemas'];
export type ContractMapNode = ContractSchemas['MapNode'];
export type ContractImageAsset = ContractSchemas['ImageAsset'];
export type ContractTaskStatus = ContractSchemas['TaskStatus'];

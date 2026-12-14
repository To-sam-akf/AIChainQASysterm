"""Application checkpoint execution; no LangGraph saver, worker or HTTP API."""
from __future__ import annotations
from uuid import uuid4
import time

from aika.research_checkpoint import ResearchUpdates
from aika.research_context import evidence_uid
from aika.research_operations import OperationBlocked
from aika.research_state import ArtifactEntry, ResearchPlan, ResearchState, revised


class ResearchExecution:
    def require_active(self, allow_completed=False):
        if self.fatal_error is not None:
            raise self.fatal_error
        from aika.task_lifecycle import require_execution_active
        require_execution_active()
        try:
            state = self.state()
        except Exception as exc:
            raise self.persistence_failed(exc) from exc
        if self.cid in self.store.execution_disabled:
            from aika.research_errors import ResearchPersistenceError
            observed = self.store.execution_observation(self.cid, self.tid, self.attempt_id)
            raise self.persistence_failed(ResearchPersistenceError(kind=observed.get('kind', 'write')))
        if state.attempt_id != self.attempt_id or (state.status not in {'pending','running'} and not (allow_completed and state.status == 'completed')):
            from aika.research_operations import ExecutionStopped
            raise ExecutionStopped('stale_attempt', '执行批次已失效，已拒绝迟到执行')
        return state

    def _write_graph(self, state, graph, *, checkpoint_id, next_node, last_completed_node, round_index, initial=False):
        from aika.research_graph_state import encode_graph_state
        from aika.research_runtime import source_dependencies
        payload = encode_graph_state(graph, task_id=self.tid, config_fingerprint=state.config_fingerprint,
            checkpoint_id=checkpoint_id, next_node=next_node, last_completed_node=last_completed_node, round_index=round_index)
        def put(value):
            if initial:
                return self.store.workspace.put(self.cid,self.tid,value)
            return self.store.save_research_object(self.cid,self.tid,attempt_id=self.attempt_id,value=value)
        shards = {}
        for field in ('retrieval_state','wave_results','candidate_entries','candidates','raw_cards','evidence_cards','result','import_bundle'):
            value = payload['state'].get(field)
            if value is None:
                continue
            content_hash = put(value)
            shard_id = 'graph-data-' + content_hash
            shards[shard_id] = ArtifactEntry(artifact_id=shard_id,content_hash=content_hash,type='graph_checkpoint',
                plan_item_id=None,stage='plan',source_dependencies=source_dependencies(value))
            payload['state'][field] = {'graph_object_ref':shard_id,'content_hash':content_hash}
        content_hash = put(payload)
        key = 'graph-' + checkpoint_id
        entry = ArtifactEntry(artifact_id=key,content_hash=content_hash,type='graph_checkpoint',plan_item_id=None,
            stage=last_completed_node or 'plan',artifact_dependencies=list(shards) +
            list(dict.fromkeys((graph.get('runtime_metadata') or {}).get('selection_audits', {}).values())))
        self._pending_graph_shards = shards
        return key,entry

    def _graph_object(self, graph, *, checkpoint_id, next_node, last_completed_node, round_index):
        return self._write_graph(self.state(),graph,checkpoint_id=checkpoint_id,next_node=next_node,
            last_completed_node=last_completed_node,round_index=round_index)

    def _read_graph(self, state):
        # Keep the encoded envelope interface used by existing internal callers.
        from aika.research_recovery import read_graph_checkpoint
        from aika.research_graph_state import encode_graph_state
        graph = read_graph_checkpoint(self.store, state)
        return encode_graph_state(graph, task_id=state.task_id, config_fingerprint=state.config_fingerprint,
            checkpoint_id=state.checkpoint_id, next_node=state.next_node,
            last_completed_node=state.last_completed_node, round_index=state.round_index)

    def initialize_inputs(self, turn, history):
        """Materialize initial DTO before begin_task, including selected imports."""
        from aika.research_graph_state import encode_graph_state
        state = ResearchState.model_validate(turn['research'])
        graph = {'question':state.original_question, 'conversation_history':history,
                 'thinking_enabled':state.effective_config.get('thinking_enabled',False),
                 'reasoning_effort':state.effective_config.get('reasoning_effort',''),
                 'import_bundle':self.import_bundle,'timings_ms':{},'errors':[]}
        if turn.get('session_memory') is not None:
            graph['session_memory'] = turn['session_memory']
            self.session_memory = turn['session_memory']
        if turn.get('session_catalog') is not None:
            graph['session_catalog'] = turn['session_catalog']
        key,entry = self._write_graph(state,graph,checkpoint_id=state.checkpoint_id,next_node='plan',
                                     last_completed_node=None,round_index=0,initial=True)
        additions = {**self._pending_graph_shards,key:entry}
        turn['research'] = revised(state,graph_checkpoint_ref=key,manifest={key:value.model_dump(mode='json') for key,value in additions.items()}).model_dump(mode='json')
        self._initial_inputs = graph

    def ensure_initial_checkpoint(self, graph):
        state = self.require_active()
        if state.graph_checkpoint_ref:
            return
        key,entry = self._graph_object(graph,checkpoint_id=state.checkpoint_id,next_node='plan',last_completed_node=None,round_index=0)
        self.commit(ResearchUpdates(manifest_additions={**self._pending_graph_shards,key:entry},research={'graph_checkpoint_ref':key}))

    def resume_graph_state(self):
        return getattr(self,'_resume_graph',None) or getattr(self,'_initial_inputs',None)

    def restore_session(self, graph):
        from aika.research_runtime import DurableArtifacts
        from aika.research_plan import ResearchPlanSession
        state = self.state()
        artifacts = DurableArtifacts.from_state(state,self.store.workspace)
        for key in list(artifacts.manifest):
            if key in state.invalidated_artifacts or artifacts.manifest[key].type == 'graph_checkpoint':
                artifacts.manifest.pop(key)
        self.session = ResearchPlanSession(graph['plan'],graph['task_plan'],plan=state.plan,
            artifacts=artifacts,on_revision=self.save_plan)
        self.session.cutoff = state.cutoff_date
        metadata = graph.get('runtime_metadata') or {}
        self.candidate_uids = dict(metadata.get('candidate_uids') or {})
        self.selected_uids = None if metadata.get('selected_uids') is None else set(metadata['selected_uids'])
        self.final_materials = metadata.get('final_materials')
        self.review_gaps = dict(metadata.get('review_gaps') or {})
        self.context_reads = list(metadata.get('context_reads') or [])
        self.as_of_exclusions = [dict(item) for item in (metadata.get('as_of_exclusions') or [])]
        self.audits.refs = dict(metadata.get('selection_audits') or {})
        self.audits.metrics = list(metadata.get('selection_audit_metrics') or [])
        coordinator = graph.get('coordinator')
        history = metadata.get('coordinator') or {}
        if coordinator:
            coordinator._rounds = list(history.get('rounds') or [])
            coordinator._timeouts = int(history.get('timeout_count', 0))
            coordinator._peak_concurrency = int(history.get('peak_concurrency', 0))
        generation = graph.get('generation_id')
        if generation:
            self.active_generation = next((o for o in state.budget.operations if o.operation_id == generation),None)
        self.import_bundle = graph.get('import_bundle')
        return self.session

    @classmethod
    def preflight_resume(cls,store,cid,tid,engine,*,expected_checkpoint_id,expected_revision,source_status=None,counter=None):
        from aika.research_graph_state import decode_graph_state
        from aika.research_runtime import live_source_status
        if source_status is None:
            source_status = getattr(engine, "research_source_status", None)
        if source_status is None:
            source_status = lambda source: live_source_status(source, retrieval_store=getattr(engine, "retrieval_store", None))
        turn=store.task(cid,tid)
        try:
            state=ResearchState.model_validate(turn.get('research'))
        except ValueError:
            raise OperationBlocked('config_incompatible','旧任务或检查点版本不能继续，请查看已有成果') from None
        if state.status=='completed':
            return cls.from_checkpoint(store,cid,tid,source_status=source_status or live_source_status,counter=counter)
        if state.checkpoint_id!=expected_checkpoint_id or state.revision!=expected_revision:
            raise OperationBlocked('checkpoint_invalid','检查点已变化，请重新读取当前状态')
        if state.status not in {'interrupted','blocked','failed'} or not state.graph_checkpoint_ref:
            raise OperationBlocked('checkpoint_invalid','任务缺少可执行检查点或已有执行正在进行')
        from aika.research_recovery import local_resume_reason, ACTIONS, MESSAGES
        reason = local_resume_reason(store, state)
        if reason:
            raise OperationBlocked(reason, MESSAGES[reason], ACTIONS[reason])
        config = getattr(engine, "config", None)
        model = config.model_id if config is not None else str(
            getattr(engine.llm_client,'model',None) or getattr(engine.llm_client,'model_id','offline'))
        if model!=state.model_id or getattr(engine,'agent_runner','')!='langgraph' or not getattr(engine,'enable_agent',False):
            raise OperationBlocked('config_incompatible','请恢复原模型和默认 LangGraph 执行配置')
        for key,value in state.effective_config.items():
            if key in vars(engine) and vars(engine)[key]!=value:
                raise OperationBlocked('config_incompatible','当前公开执行配置与冻结配置不一致')
        engine.require_ready()
        try:
            r=cls.from_checkpoint(store,cid,tid,source_status=source_status or live_source_status,
                                  counter=counter or getattr(engine,'research_token_counter',None))
        except ValueError:
            raise OperationBlocked('checkpoint_invalid','检查点引用的成果缺失或哈希不匹配，请保留原文件') from None
        explicit=getattr(engine,'research_context_budget',None)
        if explicit is not None and explicit!=r.budget:
            raise OperationBlocked('config_incompatible','上下文配置与冻结配置不一致')
        entry=state.manifest[state.graph_checkpoint_ref]
        try:
            payload=r._read_graph(state)
            graph=decode_graph_state(payload,task_id=tid,config_fingerprint=state.config_fingerprint,
                checkpoint_id=state.checkpoint_id,next_node=state.next_node,round_index=state.round_index)
        except ValueError:
            raise OperationBlocked('checkpoint_invalid','图检查点无法安全解码，请保留文件并导出可读成果') from None
        from aika.research_invalidation import source_invalidation
        recovery=source_invalidation(state,graph,r.source_status)
        if recovery and state.effective_config.get('selection_audit_version') == 1:
            # The old source-loss path jumps directly to summarize and cannot
            # supply a new, live review chain. Never reuse a revoked audit or
            # fabricate the skipped review under the new contract.
            raise OperationBlocked(recovery['reason_code'],
                '阶段审计依赖来源已失效，请保留原任务并选择有效资料另建任务')
        if recovery and (not state.plan.items or 'plan' not in graph or 'task_plan' not in graph):
            raise OperationBlocked(recovery['reason_code'],'初始输入来源已失效，缺少可安全重建的研究计划，请选择有效成果另建任务')
        r._resume_graph = graph
        if graph.get('session_memory') is not None:
            from aika.session_memory import validate_frozen_memory
            try:
                validate_frozen_memory(graph['session_memory'], store.get(cid))
            except (ValueError, TypeError, KeyError):
                raise OperationBlocked('checkpoint_invalid', '冻结记忆与原消息不匹配，请保留原任务并另建研究') from None
            r.session_memory = graph['session_memory']
        r._source_recovery = recovery
        return r

    @classmethod
    def prepare_resume(cls, store, cid, tid, engine, *, expected_checkpoint_id, expected_revision,
                       source_status=None, counter=None, request_id=None):
        from aika.research_plan import digest
        r = cls.preflight_resume(store, cid, tid, engine,
            expected_checkpoint_id=expected_checkpoint_id, expected_revision=expected_revision,
            source_status=source_status, counter=counter)
        store.resume_research_state(cid, tid, request_id=request_id or 'internal-' + digest(
            [tid, expected_checkpoint_id, expected_revision]), expected_checkpoint_id=expected_checkpoint_id,
            expected_revision=expected_revision)
        r.attempt_id = r.state().attempt_id
        r.activate_resume()
        return r

    def activate_resume(self):
        """Apply the preflight projection only after a durable attempt was claimed."""
        r = self
        store, cid, tid = self.store, self.cid, self.tid
        graph, recovery = self._resume_graph, self._source_recovery
        r.import_bundle = graph.get('import_bundle')
        try:
            if recovery:
                for value in recovery['objects'].values():
                    store.save_research_object(cid,tid,attempt_id=r.attempt_id,value=value)
                current=r.state()
                graph=recovery['graph_state']
                graph['runtime_metadata'] = {'candidate_uids':{},'selected_uids':None,'review_gaps':{},
                    'context_reads':list((graph.get('runtime_metadata') or {}).get('context_reads') or [])}
                graph['import_bundle'] = None
                checkpoint=uuid4().hex
                key,entry=r._graph_object(graph,checkpoint_id=checkpoint,next_node='summarize',last_completed_node='review',round_index=current.round_index)
                r.commit(ResearchUpdates(source_invalidation=True,base_checkpoint_id=current.checkpoint_id,base_plan_revision=current.plan.plan_revision,
                    manifest_additions={**recovery['manifest_additions'],**r._pending_graph_shards,key:entry},research={
                        'plan':recovery['plan'].model_dump(mode='json'),'invalidated_artifacts':recovery['invalidated_artifacts'],
                        'graph_checkpoint_ref':key,'checkpoint_id':checkpoint,'last_completed_node':'review','next_node':'summarize'}))
            if recovery and not graph.get('candidates'):
                raise OperationBlocked(recovery['reason_code'],'来源失效后没有足够可核验证据，已保存已有成果和缺口，不能发布报告','导出已有成果及缺口，选择有效资料另建任务')
            r._resume_graph=graph
        except Exception as exc:
            try:
                r.fail(exc)
            except Exception:
                pass
            raise
        return r

    def _normalized_plan(self,current):
        if not self.session or self.session.plan==current.plan:
            return None
        data=self.session.plan.model_dump(mode='json')
        revision=current.plan.plan_revision+1
        oldids={i.id for i in current.plan.items}
        for item in data['items']:
            if item['id'] not in oldids:
                item['created_revision']=revision
        changed=[item['id'] for item in data['items'] if next((i.model_dump(mode='json') for i in current.plan.items if i.id==item['id']),None)!=item]
        data['plan_revision']=revision
        data['change_log']=[*[c.model_dump(mode='json') for c in current.plan.change_log],
                            {'revision':revision,'reason':'节点完成后原子提交研究计划','item_ids':changed}]
        return ResearchPlan.model_validate(data)

    def checkpoint_stage(self,stage,graph,next_node):
        from aika.research_plan import digest
        current=self.require_active()
        graph=dict(graph)
        metadata={'candidate_uids':self.candidate_uids,'selected_uids':sorted(self.selected_uids) if self.selected_uids is not None else None,
                  'review_gaps':self.review_gaps,'context_reads':self.context_reads, 'final_materials':self.final_materials,
                  'selection_audits':dict(self.audits.refs), 'selection_audit_metrics':list(self.audits.metrics),
                  'as_of_exclusions': [*self.as_of_exclusions, *(self.session.as_of_exclusions if self.session else [])],
                  'coordinator':graph['coordinator'].diagnostics() if graph.get('coordinator') else {}}
        graph['runtime_metadata']=metadata
        graph['import_bundle']=self.import_bundle
        if self.active_generation:
            graph['generation_id']=self.active_generation.operation_id
        timings=dict(graph.get('timings_ms') or {})
        if graph.get('total_start') is not None:
            timings['total']=round((time.perf_counter()-graph['total_start'])*1000,2)
        graph['timings_ms']=timings
        checkpoint=uuid4().hex
        round_index=int(graph.get('round_index',current.round_index))
        key,entry=self._graph_object(graph,checkpoint_id=checkpoint,next_node=next_node,last_completed_node=stage,round_index=round_index)
        plan=self._normalized_plan(current)
        additions={**self._pending_graph_shards,key:entry}
        if self.session:
            for aid,artifact in self.session.artifacts.manifest.items():
                if aid not in current.manifest:
                    if artifact.original_object_hash:
                        self.store.save_research_object(self.cid,self.tid,attempt_id=self.attempt_id,value=self.session.artifacts.objects[artifact.original_object_hash])
                    self.store.save_research_object(self.cid,self.tid,attempt_id=self.attempt_id,value=self.session.artifacts.objects[artifact.content_hash])
                    additions[aid]=artifact
        changes={'checkpoint_id':checkpoint,'graph_checkpoint_ref':key,'last_completed_node':stage,'next_node':next_node,'round_index':round_index}
        if plan:
            changes['plan']=plan.model_dump(mode='json')
            if not current.plan.items:
                changes.update(companies=list(self.session.question_plan.companies),cutoff_date=self.session.cutoff)
        if getattr(self, '_pending_import_provenance', None):
            registry = dict(current.citation_registry)
            for artifact in additions.values():
                if artifact.evidence_uid and artifact.evidence_uid not in registry.values():
                    registry[f'E{len(registry)+1}'] = artifact.evidence_uid
            changes['import_provenance'] = [{**record, 'local_citations': registry} for record in self._pending_import_provenance]
        events=[e for e in self.pending_events if e['stage']==stage]
        committed_at = time.perf_counter()
        self.commit(ResearchUpdates(base_checkpoint_id=current.checkpoint_id,base_plan_revision=current.plan.plan_revision,
            research=changes,manifest_additions=additions,evidence_uids=list(dict.fromkeys(e.evidence_uid for e in additions.values() if e.evidence_uid))),events=events)
        if stage in {'review', 'summarize'} and self.audits.metrics:
            self.audits.metrics[-1]['checkpoint_commit_ms'] = (time.perf_counter()-committed_at)*1000
        self.pending_events=[e for e in self.pending_events if e['stage']!=stage]
        if plan:
            self.session.plan=plan
        self._stage_base=None
        self._pending_import_provenance=None

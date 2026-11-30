from aika.aika_core.config import AikaCoreConfig
from aika.curated_graph import DEFAULT_CURATED_DIR, SOURCE_CURATED_DIR
from aika.frontend_data import DEFAULT_WEB_GRAPH_DIR, LocalKnowledgeGraph
from aika.research_claims import DEFAULT_RESEARCH_DIR
from scripts.build_curated_graph import build_parser as graph_parser
from scripts.build_research_artifacts import build_parser as research_parser


def test_curated_defaults_keep_research_and_merged_graph_together():
    config = AikaCoreConfig.from_dir()
    assert config.data_dir == DEFAULT_RESEARCH_DIR == DEFAULT_CURATED_DIR == DEFAULT_WEB_GRAPH_DIR
    assert all(path.is_file() for path in (
        config.claims_path, config.dossiers_path, config.entities_path,
        config.relations_path, config.data_dir / "evidence_spans.csv",
    ))
    assert len(LocalKnowledgeGraph.from_dir(config.graph_dir).names_by_type("Company")) == 30


def test_graph_build_targets_source_without_overwriting_merged_graph():
    assert graph_parser().parse_args([]).output_dir == SOURCE_CURATED_DIR
    assert research_parser().parse_args([]).relations == SOURCE_CURATED_DIR / "relations.csv"
    assert (SOURCE_CURATED_DIR / "entities.csv").is_file()
    assert (SOURCE_CURATED_DIR / "relations.csv").is_file()

"""The generated agent definition (agent_definition.yaml)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HybridWeights(BaseModel):
    dense: float = 0.5
    bm25: float = 0.5


class RetrievalConfig(BaseModel):
    chunk_size: int = Field(default=220, ge=40, le=1200, description="prose chunk size in words")
    chunk_overlap: int = Field(default=40, ge=0, le=400, description="prose overlap in words")
    table_rows_per_chunk: int = Field(default=5, ge=1, le=100)
    top_k: int = Field(default=5, ge=1, le=20)
    hybrid_weights: HybridWeights = Field(default_factory=HybridWeights)
    min_score: float = Field(default=0.3, ge=0.0, le=1.0, description="min dense cosine to keep a chunk")
    query_rewrite: bool = False


class OutputContract(BaseModel):
    format: Literal["plain", "markdown", "bullets"] = "plain"
    must_cite_sources: bool = True
    refusal_template: str = (
        "I'm sorry, I can't help with that. It is outside what I can answer from the provided documents."
    )
    max_length: int = Field(default=180, ge=20, le=2000, description="max answer length in words")
    strip_ungrounded: bool = Field(default=False, description="post-hoc removal of answer sentences not supported "
                                                              "by the retrieved context / tool results")


class RefusalExample(BaseModel):
    question: str
    response: str


class RefusalPolicy(BaseModel):
    refuse_topics: list[str] = Field(default_factory=list)
    refuse_when_not_in_documents: bool = True
    examples: list[RefusalExample] = Field(default_factory=list)


class ToolPolicy(BaseModel):
    pre_route_lookup: bool = Field(default=False, description="deterministically call csv_lookup first when the "
                                                              "question names a value from a CSV id column")


class Location(BaseModel):
    """A place the agent serves, e.g. where its site is. ``country_code`` is ISO 3166-1 alpha-2 when known."""

    city: str
    country: str
    country_code: str = ""
    site: str = Field(default="", description="how users refer to the place, e.g. 'the depot'; used in messages")

    def label(self) -> str:
        return f"{self.city}, {self.country}"

    def described(self) -> str:
        return f"{self.site} in {self.label()}" if self.site else self.label()


class WeatherToolConfig(BaseModel):
    default_location: Location | None = Field(default=None, description="used when the model passes a vague or "
                                                                         "site name, and enforced on the result")


class ToolConfig(BaseModel):
    weather: WeatherToolConfig = Field(default_factory=WeatherToolConfig)


class FewShotExample(BaseModel):
    question: str
    answer: str


class Knowledge(BaseModel):
    docs_dir: str = "docs"  # relative to the definition file
    files: list[str] = Field(default_factory=list)


class AgentDefinition(BaseModel):
    id: str
    version: int = 1
    name: str
    description: str = ""
    model: str = ""
    system_prompt: str
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    tools: list[str] = Field(default_factory=list)
    output_contract: OutputContract = Field(default_factory=OutputContract)
    refusal_policy: RefusalPolicy = Field(default_factory=RefusalPolicy)
    tool_policy: ToolPolicy = Field(default_factory=ToolPolicy)
    tool_config: ToolConfig = Field(default_factory=ToolConfig)
    few_shot: list[FewShotExample] = Field(default_factory=list)
    knowledge: Knowledge = Field(default_factory=Knowledge)


class ToolDecision(BaseModel):
    tool: str
    accepted: bool
    proposed_by_llm: bool
    reason: str


class ToolSelection(BaseModel):
    llm_proposed: list[str]
    decisions: list[ToolDecision]

    @property
    def accepted(self) -> list[str]:
        return [d.tool for d in self.decisions if d.accepted]

import pytest

from kaos.router.gepa import GEPARouter, ModelConfig


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["local", "openai"])
@pytest.mark.parametrize("penalty", [None, 1.1])
async def test_sampling_extension_is_opt_in(provider, penalty, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "local")
    config = tmp_path / "models.yaml"
    config.write_text(f"models:\n  m:\n    provider: {provider}\n    endpoint: http://localhost:19451/v1\n"
                      + (f"    repetition_penalty: {penalty}\n" if penalty else ""))
    client = GEPARouter.from_config(str(config)).clients["m"]

    async def capture(http, url, payload, stream):
        assert ("repetition_penalty" in payload) == (penalty is not None)
        assert payload.get("repetition_penalty") == penalty
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]}

    monkeypatch.setattr("kaos.router.vllm_client.post_chat", capture)
    try:
        await client.chat("m", [{"role": "user", "content": "test"}])
    finally:
        await client.close()


@pytest.mark.parametrize("value", [-1, 0, True, "x", float("inf"), float("nan")])
def test_invalid_penalty(value):
    with pytest.raises(ValueError, match="repetition_penalty"):
        ModelConfig(name="m", repetition_penalty=value)

"""Tests de integración y unitarios para StreamApp Media PWA (BFF)."""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients.arr_client import ArrClient
from app.clients.base import ServiceUnavailableError
from app.clients.qbittorrent_client import QBittorrentClient
from app.config import Settings
from app.main import create_app
from app.services.downloads_service import (
    extract_languages,
    extract_quality,
    format_bytes,
    format_eta,
    parse_arr_timeleft,
)


def _make_test_settings() -> Settings:
    return Settings(
        seerr_url="http://jellyseerr:5055",
        seerr_api_key="seerr-test-key",
        radarr_url="http://radarr:7878",
        radarr_api_key="radarr-test-key",
        sonarr_url="http://sonarr:8989",
        sonarr_api_key="sonarr-test-key",
        qbit_url="http://qbittorrent:8080",
        qbit_username="admin",
        qbit_password="secret",
    )


def test_formatting_and_parsers() -> None:
    assert format_bytes(0) == "0 B"
    assert format_bytes(1024 * 1024 * 5) == "5.0 MB"
    assert format_eta(750) == "12m 30s"
    assert format_eta(3900) == "1h 05m"
    assert format_eta(8640000) == "∞"
    assert parse_arr_timeleft("00:12:30") == 750
    assert parse_arr_timeleft("1.02:00:00") == 93600

    assert extract_languages({"languages": [{"name": "Spanish"}]}, "") == ["Spanish"]
    assert extract_languages(
        {"languages": []}, "Dune.Part.Two.2024.2160p.WEB-DL.Castellano.Dual.mkv"
    ) == ["Dual", "Spanish"]
    assert (
        extract_quality(
            {"quality": {"quality": {"name": "Bluray-2160p"}}},
            "Ignored.Name.720p",
        )
        == "Bluray-2160p"
    )
    assert extract_quality(None, "Severance.S02E01.1080p.WEB-DL.H265") == "WEB-DL-1080p"


def test_root_and_liveness() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        assert client.get("/api/health/live").json() == {"status": "ok"}

        root = client.get("/")
        assert root.status_code == 200
        body = root.json()
        assert body["health"] == "/api/health"
        assert body["docs"] == "/api/docs"


def test_search_detail_and_request_via_seerr() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.seerr_client.search = AsyncMock(
            return_value={
                "page": 1,
                "totalPages": 1,
                "totalResults": 3,
                "results": [
                    {
                        "id": 693134,
                        "mediaType": "movie",
                        "title": "Dune: Parte Dos",
                        "releaseDate": "2024-02-27",
                        "posterPath": "/poster.jpg",
                        "voteAverage": 8.34,
                        "mediaInfo": {"status": 5},
                    },
                    {
                        "id": 95396,
                        "mediaType": "tv",
                        "name": "Separación",
                        "firstAirDate": "2022-02-18",
                        "voteAverage": 8.4,
                        "mediaInfo": {"status": 4},
                    },
                    {
                        "id": 999,
                        "mediaType": "person",
                        "name": "Denis Villeneuve",
                    },
                ],
            }
        )

        resp = client.get("/api/search", params={"query": "Dune"})
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["results"]) == 2
        assert body["results"][0]["availability"] == "available"
        assert body["results"][0]["year"] == "2024"
        assert body["results"][1]["availability"] == "partially_available"

        app.state.seerr_client.get_tv = AsyncMock(
            return_value={
                "id": 95396,
                "name": "Separación",
                "firstAirDate": "2022-02-18",
                "overview": "Sinopsis de prueba",
                "voteAverage": 8.4,
                "numberOfSeasons": 2,
                "genres": [{"name": "Drama"}, {"name": "Sci-Fi"}],
                "seasons": [
                    {"seasonNumber": 0, "name": "Especiales", "episodeCount": 2},
                    {"seasonNumber": 1, "name": "Temporada 1", "episodeCount": 9},
                    {"seasonNumber": 2, "name": "Temporada 2", "episodeCount": 10},
                ],
                "mediaInfo": {
                    "status": 4,
                    "seasons": [{"seasonNumber": 1, "status": 5}],
                    "requests": [],
                },
            }
        )

        detail_resp = client.get("/api/media/tv/95396")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["seasons"]) == 2
        assert detail["seasons"][0]["availability"] == "available"
        assert detail["seasons"][0]["requestable"] is False
        assert detail["seasons"][1]["availability"] == "unavailable"
        assert detail["seasons"][1]["requestable"] is True

        app.state.seerr_client.get_sonarr_servers = AsyncMock(return_value=[])
        app.state.sonarr_client.get_quality_profiles = AsyncMock(return_value=[])
        app.state.seerr_client.create_request = AsyncMock(return_value={"id": 42, "status": 2})
        req_resp = client.post(
            "/api/request",
            json={"media_type": "tv", "media_id": 95396, "seasons": [2]},
        )
        assert req_resp.status_code == 201
        assert req_resp.json()["request_id"] == 42
        app.state.seerr_client.create_request.assert_awaited_once_with(
            media_type="tv",
            media_id=95396,
            seasons=[2],
            is_4k=False,
            tvdb_id=None,
            server_id=None,
            profile_id=None,
            root_folder=None,
        )


def test_downloads_aggregation_matching_and_resilience() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.radarr_client.get_queue = AsyncMock(
            return_value=[
                {
                    "id": 101,
                    "title": "Dune.Part.Two.2024.Bluray-2160p.Spanish.mkv",
                    "downloadId": "ABCDEF123456",
                    "status": "downloading",
                    "trackedDownloadStatus": "warning",
                    "trackedDownloadState": "downloading",
                    "statusMessages": [
                        {"title": "Import warning", "messages": ["El archivo requiere confirmación manual."]}
                    ],
                    "quality": {"quality": {"name": "Bluray-2160p"}},
                    "languages": [{"name": "Spanish"}],
                    "movie": {"title": "Dune: Part Two", "year": 2024},
                    "size": 12000000000,
                    "sizeleft": 6000000000,
                }
            ]
        )

        app.state.sonarr_client.get_queue = AsyncMock(
            return_value=[
                {
                    "id": 201,
                    "title": "Severance.S02.1080p.WEB-DL.Multi",
                    "downloadId": "99887766AABB",
                    "status": "downloading",
                    "quality": {"quality": {"name": "WEBDL-1080p"}},
                    "languages": [],
                    "series": {"title": "Severance"},
                    "episode": {"seasonNumber": 2, "episodeNumber": 1, "title": "Hello, Ms. Cobel"},
                },
                {
                    "id": 202,
                    "title": "Severance.S02.1080p.WEB-DL.Multi",
                    "downloadId": "99887766AABB",
                    "status": "downloading",
                    "quality": {"quality": {"name": "WEBDL-1080p"}},
                    "languages": [],
                    "series": {"title": "Severance"},
                    "episode": {"seasonNumber": 2, "episodeNumber": 2, "title": "Goodbye, Mrs. Selvig"},
                },
            ]
        )

        app.state.qbit_client.get_torrents = AsyncMock(
            return_value=[
                {
                    "hash": "abcdef123456",
                    "name": "Dune.Part.Two.2024.Bluray-2160p.Spanish.mkv",
                    "state": "downloading",
                    "progress": 0.5,
                    "dlspeed": 10 * 1024 * 1024,
                    "size": 12 * 1024**3,
                    "completed": 6 * 1024**3,
                    "eta": 620,
                },
                {
                    "hash": "99887766aabb",
                    "name": "Severance.S02.1080p.WEB-DL.Multi",
                    "state": "downloading",
                    "progress": 0.75,
                    "dlspeed": 5 * 1024 * 1024,
                    "size": 8 * 1024**3,
                    "completed": 6 * 1024**3,
                    "eta": 400,
                },
                {
                    "hash": "orphanhash001",
                    "name": "Ubuntu.24.04.ISO",
                    "state": "downloading",
                    "progress": 0.2,
                    "dlspeed": 1024 * 1024,
                    "size": 2 * 1024**3,
                    "completed": 400 * 1024**2,
                    "eta": 1800,
                    "category": "misc",
                },
                {
                    "hash": "seedinghash999",
                    "name": "Completed.Torrent.1080p",
                    "state": "stalledUP",
                    "progress": 1.0,
                    "dlspeed": 0,
                    "size": 1024**3,
                    "completed": 1024**3,
                    "eta": 8640000,
                },
            ]
        )

        resp = client.get("/api/downloads")
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["summary"]["active_count"] == 3
        assert payload["summary"]["warnings_count"] == 1
        assert len(payload["items"]) == 3

        by_source = {item["source"]: item for item in payload["items"]}
        assert by_source["radarr"]["title"] == "Dune: Part Two (2024)"
        assert by_source["radarr"]["quality"] == "Bluray-2160p"
        assert by_source["radarr"]["has_alert"] is True
        assert by_source["radarr"]["alert_messages"] == ["El archivo requiere confirmación manual."]

        # Sonarr agrupa el season pack con mismo hash en una sola tarjeta
        assert by_source["sonarr"]["id"] == "201,202"
        assert by_source["sonarr"]["title"] == "Severance - S02 (E01–E02)"
        assert by_source["sonarr"]["languages"] == ["Multi"]

        # Torrent huérfano activo presente, seeding excluido por defecto
        assert by_source["qbittorrent"]["id"] == "orphanhash001"
        assert by_source["qbittorrent"]["can_blocklist"] is False

        # Resiliencia: si Sonarr cae, Radarr y qBittorrent siguen respondiendo
        app.state.sonarr_client.get_queue = AsyncMock(
            side_effect=ServiceUnavailableError("sonarr", "Sonarr caído")
        )
        resilient_resp = client.get("/api/downloads")
        assert resilient_resp.status_code == 200
        services_map = {s["service"]: s for s in resilient_resp.json()["services"]}
        assert services_map["sonarr"]["ok"] is False
        assert services_map["radarr"]["ok"] is True


def test_delete_downloads_endpoints() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.radarr_client.get_queue = AsyncMock(return_value=[])
        app.state.sonarr_client.get_queue = AsyncMock(return_value=[])
        app.state.qbit_client.get_torrents = AsyncMock(return_value=[])
        app.state.radarr_client.delete_queue_items = AsyncMock(return_value=None)
        app.state.sonarr_client.delete_queue_items = AsyncMock(return_value=None)
        app.state.qbit_client.stop_torrents = AsyncMock(return_value=None)
        app.state.qbit_client.delete_torrents = AsyncMock(return_value=None)

        r1 = client.delete(
            "/api/downloads/radarr/101",
            params={"removeFromClient": "true", "blocklist": "true"},
        )
        assert r1.status_code == 200
        app.state.radarr_client.delete_queue_items.assert_awaited_once_with(
            [101], remove_from_client=True, blocklist=True
        )

        r2 = client.delete(
            "/api/downloads/sonarr/201,202",
            params={"removeFromClient": "false", "blocklist": "false"},
        )
        assert r2.status_code == 200
        app.state.sonarr_client.delete_queue_items.assert_awaited_once_with(
            [201, 202], remove_from_client=False, blocklist=False
        )

        r3 = client.delete(
            "/api/downloads/qbittorrent/orphanhash001",
            params={"removeFromClient": "true"},
        )
        assert r3.status_code == 200
        app.state.qbit_client.stop_torrents.assert_awaited_once_with("orphanhash001")
        app.state.qbit_client.delete_torrents.assert_awaited_once_with(
            "orphanhash001", delete_files=True
        )


def test_qbittorrent_auto_relogin_on_403() -> None:
    calls = {"login": 0, "info": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            calls["login"] += 1
            return httpx.Response(200, text="Ok.")
        if request.url.path == "/api/v2/torrents/info":
            calls["info"] += 1
            if calls["info"] == 1:
                return httpx.Response(403, text="Forbidden")
            return httpx.Response(200, json=[{"hash": "abc", "name": "Test"}])
        return httpx.Response(404)

    async def run() -> list[dict]:
        client = QBittorrentClient(
            base_url="http://qbittorrent:8080",
            username="admin",
            password="secret",
        )
        await client.aclose()
        client._client = httpx.AsyncClient(
            base_url="http://qbittorrent:8080",
            transport=httpx.MockTransport(handler),
        )
        try:
            return await client.get_torrents()
        finally:
            await client.aclose()

    torrents = asyncio.run(run())
    assert len(torrents) == 1
    assert calls["login"] == 2
    assert calls["info"] == 2


def test_optional_app_token_auth() -> None:
    protected_settings = _make_test_settings().model_copy(update={"app_token": "mi-token-secreto"})
    app = create_app(protected_settings)
    with TestClient(app) as client:
        app.state.radarr_client.get_queue = AsyncMock(return_value=[])
        app.state.sonarr_client.get_queue = AsyncMock(return_value=[])
        app.state.qbit_client.get_torrents = AsyncMock(return_value=[])

        # El liveness probe para Docker HEALTHCHECK siempre responde 200 sin token
        assert client.get("/api/health/live").status_code == 200

        # Sin cabecera o con token erróneo -> 401
        assert client.get("/api/downloads").status_code == 401
        assert client.get("/api/downloads", headers={"X-App-Token": "incorrecto"}).status_code == 401
        assert client.get("/api/health").status_code == 401

        # Con cabecera X-App-Token correcta -> 200
        ok_resp = client.get("/api/downloads", headers={"X-App-Token": "mi-token-secreto"})
        assert ok_resp.status_code == 200
        assert ok_resp.json()["items"] == []


def test_delete_media_completely_tv_and_movie() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        # 1. Serie en Sonarr + cola activa + historial seeding en qBittorrent + Seerr
        app.state.seerr_client.get_tv = AsyncMock(
            return_value={
                "id": 95396,
                "name": "Separación",
                "originalName": "Severance",
                "externalIds": {"tvdbId": 371980},
                "mediaInfo": {
                    "id": 55,
                    "externalServiceId": 12,
                    "requests": [{"id": 77}],
                },
            }
        )
        app.state.sonarr_client.get_series_by_id = AsyncMock(
            return_value={"id": 12, "title": "Severance", "year": 2022}
        )
        app.state.sonarr_client.get_series_history = AsyncMock(
            return_value=[{"downloadId": "SEEDINGHASH999999999999"}]
        )
        app.state.sonarr_client.get_queue = AsyncMock(
            return_value=[{"id": 301, "seriesId": 12, "downloadId": "ACTIVEHASH123456789012"}]
        )
        app.state.sonarr_client.delete_queue_items = AsyncMock(return_value=None)
        app.state.sonarr_client.delete_series = AsyncMock(return_value=None)
        app.state.qbit_client.get_torrents = AsyncMock(
            side_effect=[
                [
                    {"hash": "seedinghash999999999999", "name": "Severance.S01.1080p", "category": "sonarr"},
                    {"hash": "activehash123456789012", "name": "Severance.S02E01.1080p", "category": "sonarr"},
                    {"hash": "manualorphan0000000001", "name": "Severance.S02E02.1080p.WEB-DL", "category": "sonarr"},
                    {"hash": "unrelated0000000000002", "name": "Other.Show.S01E01.1080p", "category": "sonarr"},
                ],
                [],
            ]
        )
        app.state.qbit_client.stop_torrents = AsyncMock(return_value=None)
        app.state.qbit_client.delete_torrents = AsyncMock(return_value=None)
        app.state.seerr_client.delete_request = AsyncMock(return_value=None)
        app.state.seerr_client.delete_media = AsyncMock(return_value=None)

        resp = client.delete("/api/media/tv/95396", params={"deleteFiles": "true"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["deleted_from_arr"] is True
        assert body["deleted_from_seerr"] is True
        assert body["removed_queue_items"] == 1
        assert body["removed_torrents"] == 3

        app.state.sonarr_client.delete_queue_items.assert_awaited_once_with(
            [301], remove_from_client=True, blocklist=False
        )
        app.state.qbit_client.delete_torrents.assert_awaited_once_with(
            "activehash123456789012|manualorphan0000000001|seedinghash999999999999",
            delete_files=True,
        )
        app.state.sonarr_client.delete_series.assert_awaited_once_with(12, delete_files=True)
        app.state.seerr_client.delete_request.assert_awaited_once_with(77)
        app.state.seerr_client.delete_media.assert_awaited_once_with(55)

        # 2. Película en Radarr sin externalServiceId (busca por tmdbId) + Seerr
        app.state.seerr_client.get_movie = AsyncMock(
            return_value={"id": 157336, "title": "Interstellar", "releaseDate": "2014-11-05", "mediaInfo": {"id": 88, "requests": []}}
        )
        app.state.radarr_client.find_movie_by_tmdb = AsyncMock(return_value={"id": 44, "tmdbId": 157336, "title": "Interstellar", "year": 2014})
        app.state.radarr_client.get_movie_history = AsyncMock(return_value=[])
        app.state.radarr_client.get_queue = AsyncMock(return_value=[])
        app.state.radarr_client.delete_movie = AsyncMock(return_value=None)
        app.state.qbit_client.get_torrents = AsyncMock(return_value=[])
        app.state.seerr_client.delete_media.reset_mock()

        resp_m = client.delete("/api/media/movie/157336", params={"deleteFiles": "true"})
        assert resp_m.status_code == 200
        app.state.radarr_client.delete_movie.assert_awaited_once_with(44, delete_files=True)
        app.state.seerr_client.delete_media.assert_awaited_once_with(88)


def test_delete_download_with_delete_media_true() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.sonarr_client.get_queue = AsyncMock(
            return_value=[
                {
                    "id": 201,
                    "seriesId": 19,
                    "downloadId": "PACKHASH111111111111",
                    "series": {"tmdbId": 95396, "title": "Severance"},
                },
                {
                    "id": 202,
                    "seriesId": 19,
                    "downloadId": "PACKHASH222222222222",
                    "series": {"tmdbId": 95396, "title": "Severance"},
                },
            ]
        )
        app.state.sonarr_client.get_series_history = AsyncMock(
            return_value=[{"downloadId": "OLDSEEDHASH3333333333"}]
        )
        app.state.sonarr_client.delete_queue_items = AsyncMock(return_value=None)
        app.state.sonarr_client.delete_series = AsyncMock(return_value=None)
        app.state.qbit_client.get_torrents = AsyncMock(
            side_effect=[
                [
                    {"hash": "packhash111111111111", "name": "Severance.S02E01", "category": "sonarr"},
                    {"hash": "packhash222222222222", "name": "Severance.S02E02", "category": "sonarr"},
                    {"hash": "oldseedhash3333333333", "name": "Severance.S01.Pack", "category": "sonarr"},
                ],
                [],
            ]
        )
        app.state.qbit_client.stop_torrents = AsyncMock(return_value=None)
        app.state.qbit_client.delete_torrents = AsyncMock(return_value=None)
        app.state.seerr_client.get_tv = AsyncMock(
            return_value={"id": 95396, "mediaInfo": {"id": 55, "requests": []}}
        )
        app.state.seerr_client.delete_media = AsyncMock(return_value=None)

        resp = client.delete(
            "/api/downloads/sonarr/201",
            params={"removeFromClient": "true", "blocklist": "false", "deleteMedia": "true"},
        )
        assert resp.status_code == 200
        assert resp.json()["delete_media"] is True
        assert resp.json()["removed_torrents"] == 3
        app.state.sonarr_client.delete_queue_items.assert_awaited_once_with(
            [201, 202], remove_from_client=True, blocklist=False
        )
        app.state.qbit_client.delete_torrents.assert_awaited_once_with(
            "oldseedhash3333333333|packhash111111111111|packhash222222222222",
            delete_files=True,
        )
        app.state.sonarr_client.delete_series.assert_awaited_once_with(19, delete_files=True)
        app.state.seerr_client.delete_media.assert_awaited_once_with(55)


def test_list_and_cancel_requests() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.seerr_client.get_requests = AsyncMock(
            return_value={
                "results": [
                    {
                        "id": 501,
                        "status": 2,
                        "type": "tv",
                        "createdAt": "2026-12-08T10:00:00.000Z",
                        "media": {"id": 55, "tmdbId": 95396, "externalServiceId": 12, "mediaType": "tv", "status": 4},
                        "seasons": [{"seasonNumber": 1}, {"seasonNumber": 2}],
                        "requestedBy": {"displayName": "Miguel"},
                    },
                    {
                        "id": 502,
                        "status": 2,
                        "type": "movie",
                        "createdAt": "2026-12-08T11:00:00.000Z",
                        "media": {"id": 88, "tmdbId": 157336, "externalServiceId": 44, "mediaType": "movie", "status": 3},
                        "requestedBy": {"username": "miguel"},
                    },
                ]
            }
        )
        app.state.seerr_client.get_tv = AsyncMock(
            return_value={
                "id": 95396,
                "name": "Separación",
                "firstAirDate": "2022-02-18",
                "posterPath": "/sev.jpg",
                "voteAverage": 8.4,
            }
        )
        app.state.seerr_client.get_movie = AsyncMock(
            return_value={
                "id": 157336,
                "title": "Interstellar",
                "releaseDate": "2014-11-05",
                "posterPath": "/int.jpg",
                "voteAverage": 8.5,
            }
        )
        app.state.radarr_client.get_movies = AsyncMock(
            return_value=[{"id": 44, "tmdbId": 157336, "hasFile": False, "monitored": True, "isAvailable": True}]
        )
        app.state.sonarr_client.get_all_series = AsyncMock(
            return_value=[
                {
                    "id": 12,
                    "tmdbId": 95396,
                    "monitored": True,
                    "statistics": {"episodeFileCount": 9, "episodeCount": 12, "totalEpisodeCount": 14},
                }
            ]
        )
        app.state.radarr_client.get_quality_profiles = AsyncMock(
            return_value=[{"id": 4, "name": "HD-1080p"}, {"id": 5, "name": "Ultra-HD"}]
        )
        app.state.sonarr_client.get_quality_profiles = AsyncMock(
            return_value=[{"id": 4, "name": "HD-1080p"}, {"id": 6, "name": "4K-2160p"}]
        )
        app.state.radarr_client.get_queue = AsyncMock(return_value=[])
        app.state.sonarr_client.get_queue = AsyncMock(return_value=[])
        app.state.qbit_client.get_torrents = AsyncMock(return_value=[])
        app.state.seerr_client.delete_request = AsyncMock(return_value=None)

        resp = client.get("/api/requests")
        assert resp.status_code == 200
        body = resp.json()
        assert body["summary"]["total_count"] == 2
        assert body["items"][0]["status_stage"] == "missing_release"
        assert "Faltan 3 de 12 episodios" in body["items"][0]["status_reason"]
        assert body["items"][1]["status_stage"] == "missing_release"
        assert "Sin release" in body["items"][1]["status_reason"]
        assert body["items"][0]["quality_label"] == "HD"
        assert body["items"][1]["quality_label"] == "HD"

        del_resp = client.delete("/api/requests/502")
        assert del_resp.status_code == 200
        app.state.seerr_client.delete_request.assert_awaited_once_with(502)


def test_processing_diagnostic_and_manual_search() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.seerr_client.get_tv = AsyncMock(
            return_value={
                "id": 95396,
                "name": "Separación",
                "firstAirDate": "2022-02-18",
                "overview": "Sinopsis",
                "seasons": [{"seasonNumber": 1, "name": "Temporada 1", "episodeCount": 3}],
                "mediaInfo": {"status": 3, "externalServiceId": 12, "seasons": [], "requests": []},
            }
        )
        app.state.sonarr_client.get_series_by_id = AsyncMock(return_value={"id": 12, "title": "Severance"})
        app.state.sonarr_client.get_queue = AsyncMock(return_value=[])
        app.state.qbit_client.get_torrents = AsyncMock(return_value=[])
        app.state.sonarr_client.get_series_episodes = AsyncMock(
            return_value=[
                {"seasonNumber": 1, "episodeNumber": 1, "hasFile": True, "monitored": True, "airDateUtc": "2022-02-18T00:00:00Z"},
                {"seasonNumber": 1, "episodeNumber": 2, "hasFile": False, "monitored": True, "airDateUtc": "2022-02-25T00:00:00Z"},
                {"seasonNumber": 1, "episodeNumber": 3, "hasFile": False, "monitored": True, "airDateUtc": "2028-01-01T00:00:00Z"},
            ]
        )
        app.state.sonarr_client.trigger_series_search = AsyncMock(return_value={"id": 700})

        detail_resp = client.get("/api/media/tv/95396")
        assert detail_resp.status_code == 200
        diag = detail_resp.json()["diagnostic"]
        assert diag["stage"] == "missing_release"
        assert diag["missing_episodes"] == ["S01E02"]
        assert diag["downloaded_episodes_count"] == 1
        assert diag["aired_episodes_count"] == 2
        assert diag["upcoming_episodes_count"] == 1
        assert diag["can_trigger_search"] is True

        search_resp = client.post("/api/media/tv/95396/search")
        assert search_resp.status_code == 200
        assert search_resp.json()["service"] == "sonarr"
        app.state.sonarr_client.trigger_series_search.assert_awaited_once_with(12)


def test_quality_selection_hd_and_4k_routing() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        # 1) Servidor único Radarr con perfiles HD-1080p (4) y Ultra-HD (5)
        app.state.seerr_client.get_radarr_servers = AsyncMock(
            return_value=[
                {
                    "id": 0,
                    "name": "Radarr",
                    "is4k": False,
                    "isDefault": True,
                    "activeProfileId": 4,
                    "activeDirectory": "/movies",
                }
            ]
        )
        app.state.radarr_client.get_quality_profiles = AsyncMock(
            return_value=[
                {"id": 1, "name": "Any"},
                {"id": 4, "name": "HD-1080p"},
                {"id": 5, "name": "Ultra-HD"},
            ]
        )
        app.state.seerr_client.create_request = AsyncMock(return_value={"id": 101, "status": 2})

        r_4k = client.post(
            "/api/request",
            json={"media_type": "movie", "media_id": 693134, "quality": "4k", "is_4k": True},
        )
        assert r_4k.status_code == 201
        body_4k = r_4k.json()
        assert body_4k["quality"] == "4k"
        assert body_4k["profile_name"] == "Ultra-HD"
        assert "4K" in body_4k["message"]
        app.state.seerr_client.create_request.assert_awaited_with(
            media_type="movie",
            media_id=693134,
            seasons=None,
            is_4k=False,
            tvdb_id=None,
            server_id=0,
            profile_id=5,
            root_folder="/movies",
        )

        r_hd = client.post(
            "/api/request",
            json={"media_type": "movie", "media_id": 693134, "quality": "hd", "is_4k": False},
        )
        assert r_hd.status_code == 201
        body_hd = r_hd.json()
        assert body_hd["quality"] == "hd"
        assert body_hd["profile_name"] == "HD-1080p"
        app.state.seerr_client.create_request.assert_awaited_with(
            media_type="movie",
            media_id=693134,
            seasons=None,
            is_4k=False,
            tvdb_id=None,
            server_id=0,
            profile_id=4,
            root_folder="/movies",
        )

        # 2) Servidor 4K dedicado en Seerr -> envía is_4k=True
        app.state.seerr_client.get_radarr_servers = AsyncMock(
            return_value=[
                {"id": 0, "name": "Radarr HD", "is4k": False, "isDefault": True, "activeDirectory": "/movies"},
                {"id": 1, "name": "Radarr 4K", "is4k": True, "isDefault": True, "activeDirectory": "/movies-4k"},
            ]
        )
        r_srv4k = client.post(
            "/api/request",
            json={"media_type": "movie", "media_id": 157336, "quality": "4k", "is_4k": True},
        )
        assert r_srv4k.status_code == 201
        app.state.seerr_client.create_request.assert_awaited_with(
            media_type="movie",
            media_id=157336,
            seasons=None,
            is_4k=True,
            tvdb_id=None,
            server_id=1,
            profile_id=None,
            root_folder="/movies-4k",
        )

        # 3) Sin servidor 4K ni perfil 4K en Radarr -> error 400 explicativo
        app.state.seerr_client.get_radarr_servers = AsyncMock(
            return_value=[{"id": 0, "name": "Radarr", "is4k": False, "isDefault": True}]
        )
        app.state.radarr_client.get_quality_profiles = AsyncMock(
            return_value=[{"id": 4, "name": "HD-1080p"}]
        )
        r_missing = client.post(
            "/api/request",
            json={"media_type": "movie", "media_id": 157336, "quality": "4k", "is_4k": True},
        )
        assert r_missing.status_code == 400
        assert "perfil 4K" in r_missing.json()["detail"]


def test_sonarr_separate_episodes_include_series_grouping_metadata() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.radarr_client.get_queue = AsyncMock(return_value=[])
        app.state.sonarr_client.get_queue = AsyncMock(
            return_value=[
                {
                    "id": 301,
                    "seriesId": 77,
                    "title": "Stranger.Things.S01E01.2160p.WEB-DL",
                    "downloadId": "HASH_EP1",
                    "status": "downloading",
                    "quality": {"quality": {"name": "WEBDL-2160p"}},
                    "languages": [{"name": "Spanish"}],
                    "series": {"id": 77, "title": "Stranger Things"},
                    "episode": {"seasonNumber": 1, "episodeNumber": 1, "title": "Chapter One"},
                },
                {
                    "id": 302,
                    "seriesId": 77,
                    "title": "Stranger.Things.S01E02.2160p.WEB-DL",
                    "downloadId": "HASH_EP2",
                    "status": "downloading",
                    "quality": {"quality": {"name": "WEBDL-2160p"}},
                    "languages": [{"name": "Spanish"}],
                    "series": {"id": 77, "title": "Stranger Things"},
                    "episode": {"seasonNumber": 1, "episodeNumber": 2, "title": "Chapter Two"},
                },
            ]
        )
        app.state.qbit_client.get_torrents = AsyncMock(
            return_value=[
                {"hash": "hash_ep1", "name": "Stranger.Things.S01E01", "state": "downloading", "progress": 0.4, "dlspeed": 5 * 1024**2, "size": 2 * 1024**3, "completed": 800 * 1024**2, "eta": 300},
                {"hash": "hash_ep2", "name": "Stranger.Things.S01E02", "state": "downloading", "progress": 0.6, "dlspeed": 7 * 1024**2, "size": 2 * 1024**3, "completed": 1200 * 1024**2, "eta": 180},
            ]
        )

        resp = client.get("/api/downloads")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 2
        for item in items:
            assert item["series_id"] == 77
            assert item["series_title"] == "Stranger Things"
            assert item["season_number"] == 1
        codes = sorted(item["episode_code"] for item in items)
        assert codes == ["S01E01", "S01E02"]


def test_force_import_download_radarr_and_sonarr() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        exact_radarr_dl_id = "F0100D1CB7B651660477B679CAF7173FE45A2E14"
        radarr_queue = [
            {
                "id": 385,
                "movieId": 44,
                "title": "La Odisea (2026).mkv",
                "downloadId": exact_radarr_dl_id,
                "status": "completed",
                "trackedDownloadStatus": "warning",
                "trackedDownloadState": "importPending",
                "statusMessages": [
                    {
                        "title": "La Odisea.mkv",
                        "messages": [
                            "Found matching movie via grab history, but release was matched to movie by ID. Manual Import required."
                        ],
                    }
                ],
                "quality": {"quality": {"id": 4, "name": "HDTV-1080p"}},
                "languages": [{"id": 3, "name": "Spanish"}],
                "movie": {"id": 44, "title": "The Odyssey", "year": 2026},
                "size": 9949120712,
                "sizeleft": 0,
            }
        ]
        sonarr_queue = [
            {
                "id": 401,
                "seriesId": 12,
                "episodeId": 901,
                "title": "Severance.S02E01.1080p.mkv",
                "downloadId": "SONARR_EXACT_HASH_1",
                "status": "completed",
                "trackedDownloadStatus": "warning",
                "trackedDownloadState": "importBlocked",
                "statusMessages": [{"title": "Import", "messages": ["Manual Import required"]}],
                "quality": {"quality": {"id": 3, "name": "WEBDL-1080p"}},
                "languages": [{"id": 3, "name": "Spanish"}],
                "series": {"id": 12, "title": "Severance"},
                "episode": {"seasonNumber": 2, "episodeNumber": 1, "title": "Hello"},
                "size": 2000000000,
                "sizeleft": 0,
            }
        ]
        app.state.radarr_client.get_queue = AsyncMock(return_value=radarr_queue)
        app.state.sonarr_client.get_queue = AsyncMock(return_value=sonarr_queue)
        app.state.qbit_client.get_torrents = AsyncMock(return_value=[])

        dl_resp = client.get("/api/downloads")
        assert dl_resp.status_code == 200
        by_source = {item["source"]: item for item in dl_resp.json()["items"]}
        assert by_source["radarr"]["can_force_import"] is True
        assert by_source["sonarr"]["can_force_import"] is True

        app.state.radarr_client.get_manual_import_files = AsyncMock(
            return_value=[
                {
                    "path": "/downloads/The.Odyssey.2026/sample.mkv",
                    "relativePath": "sample.mkv",
                    "movie": None,
                    "rejections": [{"reason": "Sample"}],
                },
                {
                    "path": "/downloads/The.Odyssey.2026/La Odisea (2026).mkv",
                    "relativePath": "La Odisea (2026).mkv",
                    "folderName": "The.Odyssey.2026",
                    "movie": None,
                    "quality": {"quality": {"id": 4, "name": "HDTV-1080p"}},
                    "languages": [{"id": 3, "name": "Spanish"}],
                    "releaseGroup": "NOBS",
                    "indexerFlags": 0,
                    "rejections": [],
                },
            ]
        )
        app.state.radarr_client.trigger_manual_import = AsyncMock(return_value={"id": 777})

        imp_radarr = client.post("/api/downloads/radarr/385/import")
        assert imp_radarr.status_code == 200
        body_r = imp_radarr.json()
        assert body_r["success"] is True
        assert body_r["imported_files"] == 1
        assert body_r["command_id"] == 777

        app.state.radarr_client.get_manual_import_files.assert_awaited_once_with(
            download_id=exact_radarr_dl_id, filter_existing_files=True
        )
        app.state.radarr_client.trigger_manual_import.assert_awaited_once()
        sent_files = app.state.radarr_client.trigger_manual_import.call_args.args[0]
        assert len(sent_files) == 1
        assert sent_files[0]["movieId"] == 44
        assert sent_files[0]["downloadId"] == exact_radarr_dl_id
        assert sent_files[0]["path"] == "/downloads/The.Odyssey.2026/La Odisea (2026).mkv"

        # Sonarr fallback con episodeId de la cola si episodes del candidato viene vacío
        app.state.sonarr_client.get_manual_import_files = AsyncMock(
            return_value=[
                {
                    "path": "/downloads/Severance.S02E01.mkv",
                    "series": None,
                    "episodes": [],
                    "releaseType": "singleEpisode",
                }
            ]
        )
        app.state.sonarr_client.trigger_manual_import = AsyncMock(return_value={"id": 778})

        imp_sonarr = client.post("/api/downloads/sonarr/401/import")
        assert imp_sonarr.status_code == 200
        assert imp_sonarr.json()["command_id"] == 778
        sent_sonarr_files = app.state.sonarr_client.trigger_manual_import.call_args.args[0]
        assert sent_sonarr_files[0]["seriesId"] == 12
        assert sent_sonarr_files[0]["episodeIds"] == [901]
        assert sent_sonarr_files[0]["downloadId"] == "SONARR_EXACT_HASH_1"


def test_force_import_media_from_detail() -> None:
    app = create_app(_make_test_settings())
    with TestClient(app) as client:
        app.state.seerr_client.get_movie = AsyncMock(
            return_value={
                "id": 1368337,
                "title": "The Odyssey",
                "releaseDate": "2026-07-17",
                "overview": "Sinopsis",
                "mediaInfo": {"status": 3, "externalServiceId": 44, "requests": []},
            }
        )
        app.state.radarr_client.get_movie_by_id = AsyncMock(
            return_value={"id": 44, "tmdbId": 1368337, "title": "The Odyssey", "hasFile": False}
        )
        app.state.radarr_client.get_queue = AsyncMock(
            return_value=[
                {
                    "id": 385,
                    "movieId": 44,
                    "downloadId": "HASH_ODYSSEY_UPPER",
                    "status": "completed",
                    "trackedDownloadStatus": "warning",
                    "trackedDownloadState": "importPending",
                    "statusMessages": [{"title": "Import", "messages": ["Manual Import required."]}],
                    "quality": {"quality": {"id": 4, "name": "HDTV-1080p"}},
                    "languages": [{"id": 3, "name": "Spanish"}],
                    "size": 1000,
                    "sizeleft": 0,
                }
            ]
        )
        app.state.qbit_client.get_torrents = AsyncMock(return_value=[])
        app.state.radarr_client.get_manual_import_files = AsyncMock(
            return_value=[
                {
                    "path": "/downloads/The.Odyssey.2026.mkv",
                    "movie": {"id": 44},
                    "quality": {"quality": {"id": 4, "name": "HDTV-1080p"}},
                    "languages": [{"id": 3, "name": "Spanish"}],
                }
            ]
        )
        app.state.radarr_client.trigger_manual_import = AsyncMock(return_value={"id": 888})

        detail_resp = client.get("/api/media/movie/1368337")
        assert detail_resp.status_code == 200
        diag = detail_resp.json()["diagnostic"]
        assert diag["stage"] == "import_blocked"
        assert diag["can_force_import"] is True

        imp_resp = client.post("/api/media/movie/1368337/import")
        assert imp_resp.status_code == 200
        body = imp_resp.json()
        assert body["success"] is True
        assert body["service"] == "radarr"
        assert body["imported_files"] == 1
        assert body["command_id"] == 888
        app.state.radarr_client.trigger_manual_import.assert_awaited_once()


def test_delete_order_purges_qbit_before_arr_queue_and_sends_delete_files_true() -> None:
    # 1. Verificar orden de ejecución en borrado total: qBittorrent (stop + deleteFiles=true) ANTES que Sonarr
    app = create_app(_make_test_settings())
    call_order: list[str] = []

    with TestClient(app) as client:
        app.state.seerr_client.get_tv = AsyncMock(
            return_value={
                "id": 96677,
                "name": "Lupin",
                "originalName": "Lupin",
                "externalIds": {"tvdbId": 374129},
                "mediaInfo": {"id": 60, "externalServiceId": 25, "requests": [{"id": 99}]},
            }
        )
        app.state.sonarr_client.get_series_by_id = AsyncMock(
            return_value={"id": 25, "title": "Lupin", "year": 2021}
        )
        app.state.sonarr_client.get_series_history = AsyncMock(
            return_value=[{"downloadId": "LUPINHASH000000000001"}]
        )
        app.state.sonarr_client.get_queue = AsyncMock(
            return_value=[
                {
                    "id": 510,
                    "seriesId": 25,
                    "title": "Lupin.2021.S04.1080p.WEB-DL",
                    "downloadId": "LUPINHASH000000000001",
                }
            ]
        )

        torrents_calls = 0

        async def _qbit_list() -> list[dict]:
            nonlocal torrents_calls
            torrents_calls += 1
            if torrents_calls == 1:
                return [
                    {
                        "hash": "lupinhash000000000001",
                        "name": "Lupin.2021.S04.1080p.WEB-DL",
                        "category": "sonarr",
                    }
                ]
            return []

        async def _qbit_stop(hashes: str) -> None:
            call_order.append(f"qbit.stop:{hashes}")

        async def _qbit_delete(hashes: str, *, delete_files: bool = True) -> None:
            call_order.append(f"qbit.delete:{hashes}:delete_files={delete_files}")

        async def _sonarr_del_queue(q_ids: list[int], *, remove_from_client: bool = True, blocklist: bool = False) -> None:
            call_order.append(f"sonarr.delete_queue:{q_ids}")

        async def _sonarr_del_series(series_id: int, *, delete_files: bool = True, add_import_list_exclusion: bool = False) -> None:
            call_order.append(f"sonarr.delete_series:{series_id}:delete_files={delete_files}")

        app.state.qbit_client.get_torrents = AsyncMock(side_effect=_qbit_list)
        app.state.qbit_client.stop_torrents = AsyncMock(side_effect=_qbit_stop)
        app.state.qbit_client.delete_torrents = AsyncMock(side_effect=_qbit_delete)
        app.state.sonarr_client.delete_queue_items = AsyncMock(side_effect=_sonarr_del_queue)
        app.state.sonarr_client.delete_series = AsyncMock(side_effect=_sonarr_del_series)
        app.state.seerr_client.delete_request = AsyncMock(return_value=None)
        app.state.seerr_client.delete_media = AsyncMock(return_value=None)

        resp = client.delete("/api/media/tv/96677", params={"deleteFiles": "true"})
        assert resp.status_code == 200
        assert resp.json()["removed_torrents"] == 1
        assert call_order == [
            "qbit.stop:lupinhash000000000001",
            "qbit.delete:lupinhash000000000001:delete_files=True",
            "sonarr.delete_queue:[510]",
            "sonarr.delete_series:25:delete_files=True",
        ]

    # 2. Verificar a nivel HTTP real que qBittorrent recibe Origin/Referer + deleteFiles=true y Sonarr/Radarr deleteFiles=true
    qbit_requests: list[tuple[str, str, str, str]] = []

    def qbit_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(200, text="Ok.")
        if request.url.path == "/api/v2/torrents/stop":
            qbit_requests.append((request.url.path, request.content.decode(), request.headers.get("origin", ""), request.headers.get("referer", "")))
            return httpx.Response(404)  # fuerza fallback a /pause para qBit 4.x
        if request.url.path in ("/api/v2/torrents/pause", "/api/v2/torrents/delete"):
            qbit_requests.append((request.url.path, request.content.decode(), request.headers.get("origin", ""), request.headers.get("referer", "")))
            return httpx.Response(200, text="")
        return httpx.Response(404)

    arr_requests: list[tuple[str, str]] = []

    def arr_handler(request: httpx.Request) -> httpx.Response:
        arr_requests.append((str(request.url.path), str(request.url.query)))
        return httpx.Response(200, json={})

    async def verify_http_wire() -> None:
        qbit = QBittorrentClient(base_url="http://qbittorrent:8080", username="admin", password="secret")
        await qbit.aclose()
        qbit._client = httpx.AsyncClient(base_url="http://qbittorrent:8080", transport=httpx.MockTransport(qbit_handler))

        sonarr = ArrClient(service_name="sonarr", base_url="http://sonarr:8989", api_key="k")
        await sonarr.aclose()
        sonarr._client = httpx.AsyncClient(base_url="http://sonarr:8989", transport=httpx.MockTransport(arr_handler))

        radarr = ArrClient(service_name="radarr", base_url="http://radarr:7878", api_key="k")
        await radarr.aclose()
        radarr._client = httpx.AsyncClient(base_url="http://radarr:7878", transport=httpx.MockTransport(arr_handler))

        try:
            await qbit.stop_torrents("lupinhash123")
            await qbit.delete_torrents("lupinhash123", delete_files=True)
            await sonarr.delete_series(25, delete_files=True)
            await radarr.delete_movie(44, delete_files=True)
        finally:
            await qbit.aclose()
            await sonarr.aclose()
            await radarr.aclose()

    asyncio.run(verify_http_wire())
    assert [r[0] for r in qbit_requests] == [
        "/api/v2/torrents/stop",
        "/api/v2/torrents/pause",
        "/api/v2/torrents/delete",
    ]
    _, del_body, origin_hdr, referer_hdr = qbit_requests[-1]
    assert "hashes=lupinhash123" in del_body
    assert "deleteFiles=true" in del_body
    assert origin_hdr == "http://qbittorrent:8080"
    assert referer_hdr == "http://qbittorrent:8080"
    assert arr_requests[0][0] == "/api/v3/series/25"
    assert "deleteFiles=true" in arr_requests[0][1]
    assert arr_requests[1][0] == "/api/v3/movie/44"
    assert "deleteFiles=true" in arr_requests[1][1]








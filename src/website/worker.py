import asyncio
import logging

from src.website.scheduler_store import (
    claim_due_monitors,
    save_check_result
)

from src.website.service import check_website


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("telrynox.website_worker")


BATCH_SIZE = 5
MAX_CONCURRENT_CHECKS = 5
POLL_INTERVAL_SECONDS = 2


async def process_monitor(
    monitor: dict,
    semaphore: asyncio.Semaphore
):
    """
    Execute and persist one website monitoring check.
    """

    monitor_id = monitor["monitor_id"]
    customer_id = monitor["customer_id"]

    async with semaphore:

        logger.info(
            "Checking website: %s | %s",
            monitor["name"],
            monitor["url"]
        )

        try:
            result = await check_website(
                url=monitor["url"],
                timeout_seconds=monitor["timeout_seconds"]
            )

        except Exception:
            logger.exception(
                "Unexpected monitoring error: %s",
                monitor_id
            )

            result = {
                "is_available": False,
                "http_status_code": None,
                "response_time_ms": None,
                "ssl_valid": None,
                "ssl_expiry_date": None,
                "error_message": "Unexpected monitoring error."
            }

        try:
            saved = await asyncio.to_thread(
                save_check_result,
                monitor_id,
                customer_id,
                result
            )

            if saved:
                logger.info(
                    "Check saved | %s | Available: %s | Status: %s",
                    monitor_id,
                    result["is_available"],
                    result["http_status_code"]
                )
            else:
                logger.warning(
                    "Monitor inactive or deleted; result not saved: %s",
                    monitor_id
                )

        except Exception:
            logger.exception(
                "Could not save monitoring result: %s",
                monitor_id
            )


async def run_worker():

    semaphore = asyncio.Semaphore(
        MAX_CONCURRENT_CHECKS
    )

    logger.info("Telrynox website monitoring worker started")

    while True:

        try:
            # Database operations run in a background thread
            # so they do not block the asynchronous event loop.
            monitors = await asyncio.to_thread(
                claim_due_monitors,
                BATCH_SIZE
            )

            if not monitors:
                await asyncio.sleep(
                    POLL_INTERVAL_SECONDS
                )
                continue

            logger.info(
                "Claimed %s website monitors",
                len(monitors)
            )

            tasks = [
                process_monitor(monitor, semaphore)
                for monitor in monitors
            ]

            await asyncio.gather(*tasks)

        except asyncio.CancelledError:
            logger.info("Worker shutdown requested")
            raise

        except Exception:
            logger.exception(
                "Worker iteration failed"
            )

            await asyncio.sleep(
                POLL_INTERVAL_SECONDS
            )


if __name__ == "__main__":

    try:
        asyncio.run(run_worker())

    except KeyboardInterrupt:
        logger.info("Telrynox website worker stopped")
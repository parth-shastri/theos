import { headers } from "next/headers";
import TelegramBrowser from "../../../components/TelegramBrowser";

export const dynamic = "force-dynamic";

export default async function MiniBrowser() {
  const nonce = (await headers()).get("x-nonce");
  return <TelegramBrowser nonce={nonce} />;
}

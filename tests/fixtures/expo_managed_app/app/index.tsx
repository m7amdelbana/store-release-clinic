import { CameraView } from 'expo-camera';
import * as Location from 'expo-location';

const SUMMARY_URL = 'https://api.openai.com/v1/responses';

export default function Home() {
  async function summarise(notes: string) {
    await fetch(SUMMARY_URL, { method: 'POST', body: JSON.stringify({ input: notes }) });
  }
  return <CameraView style={{ flex: 1 }} />;
}

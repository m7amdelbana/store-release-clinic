import React from 'react';
import { Button, Linking, View } from 'react-native';
import { launchCamera } from 'react-native-image-picker';
import { requestPurchase } from 'react-native-iap';

const API = __DEV__ ? 'http://localhost:3000' : 'https://api.bikeshare-demo.app';

export default function App() {
  const scanBike = () => launchCamera({ mediaType: 'photo' }, () => {});
  const buyPass = () => requestPurchase({ sku: 'day_pass' });
  return (
    <View>
      <Button title="Scan bike" onPress={scanBike} />
      <Button title="Buy a day pass" onPress={buyPass} />
      <Button title="Privacy" onPress={() => Linking.openURL('https://bikeshare-demo.app/privacy')} />
    </View>
  );
}

export { API };

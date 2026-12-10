import { useCallback } from 'react';
import { ChatLayout } from './components/ChatLayout';
import { useChatStream } from './hooks/useChatStream';
import { useGeolocation } from './hooks/useGeolocation';
import type { GeoLocation, HouseholdProfile } from './types/chat';

export default function App() {
  const {
    conversation,
    messages,
    streamingText,
    isStreaming,
    isLoadingConversation,
    isUpdatingContext,
    activeTool,
    error,
    sendMessage,
    stopGeneration,
    retry,
    dismissError,
    updateContext,
  } = useChatStream();

  const geo = useGeolocation();
  const { request: requestLocation } = geo;

  const handleShareLocation = useCallback(
    async (reference: string) => {
      const position = await requestLocation();
      const location: GeoLocation = {
        latitude: position.latitude,
        longitude: position.longitude,
        neighborhood_or_city:
          reference.trim().length > 0 ? reference.trim() : null,
      };
      await updateContext({ location });
    },
    [requestLocation, updateContext],
  );

  const handleClearLocation = useCallback(async () => {
    await updateContext({ location: null });
  }, [updateContext]);

  const handleSaveHousehold = useCallback(
    async (household: HouseholdProfile) => {
      await updateContext({ household });
    },
    [updateContext],
  );

  return (
    <ChatLayout
      conversation={conversation}
      messages={messages}
      streamingText={streamingText}
      isStreaming={isStreaming}
      isLoadingConversation={isLoadingConversation}
      isUpdatingContext={isUpdatingContext}
      activeTool={activeTool}
      error={error}
      geoStatus={geo.status}
      geoError={geo.errorMessage}
      onSend={sendMessage}
      onStop={stopGeneration}
      onRetry={retry}
      onDismissError={dismissError}
      onSaveHousehold={handleSaveHousehold}
      onShareLocation={handleShareLocation}
      onClearLocation={handleClearLocation}
    />
  );
}

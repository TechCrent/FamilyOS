import { useNavigationBuilder, createNavigatorFactory, StackRouter, type ParamListBase, type StackActionHelpers, type StackNavigationState, type StackRouterOptions } from "@react-navigation/native";
import { NativeStackView, type NativeStackNavigationEventMap, type NativeStackNavigationOptions, type NativeStackNavigatorProps } from "@react-navigation/native-stack";
import { withLayoutContext } from "expo-router";
import { withoutMovedPages } from "@/lib/pageStack";

type State = StackNavigationState<ParamListBase>;

let copies = 0;
const newKey = (name: string) => `${name}-copy-${(copies += 1)}`;

/** The usual stack router, except that a page already open is never dragged forward (see lib/pageStack). */
const PageRouter: typeof StackRouter = (options) => {
  const router = StackRouter(options);
  return {
    ...router,
    getStateForAction(state, action, opts) {
      const next = router.getStateForAction(state, action, opts);
      return next && next.stale === false ? withoutMovedPages(state, next as typeof state, newKey) : next;
    },
  };
};

function PageStackNavigator({ id, initialRouteName, children, layout, screenListeners, screenOptions, screenLayout, ...rest }: NativeStackNavigatorProps) {
  const { state, describe, descriptors, navigation, NavigationContent } = useNavigationBuilder<
    State, StackRouterOptions, StackActionHelpers<ParamListBase>, NativeStackNavigationOptions, NativeStackNavigationEventMap
  >(PageRouter, {
    id, initialRouteName, children, layout, screenListeners, screenOptions, screenLayout,
  });
  return (
    <NavigationContent>
      <NativeStackView {...rest} state={state} navigation={navigation} descriptors={descriptors} describe={describe} />
    </NavigationContent>
  );
}

const { Navigator } = createNavigatorFactory(PageStackNavigator)();

/** The app's stack of pages. */
export const PageStack = withLayoutContext<NativeStackNavigationOptions, typeof Navigator, State, NativeStackNavigationEventMap>(Navigator);
